/ Disposable startup cache. Never change the tickerplant's retention manifest.
.recovery.root:.cfg.path["recovery"];
.recovery.file:.cfg.path["recovery/checkpoint"];
.recovery.stamps:{[]
    stamps:system "python3 -m scripts.recovery_stamp";
    if[not "end"~last stamps; '"Cannot fingerprint recovery files"];
    if[not all 64=count each -1_stamps; '"Invalid recovery fingerprints"];
    -1_stamps
    };

/ Each symbol has its own sorted, memory-mapped ID column.
.recovery.path:{[kind;i]
    .cfg.path["recovery/ids/",kind,string[i],"/"]
    };

.recovery.writeIds:{[kind;rows;previous]
    symbols:distinct (key previous),rows`sym;
    i:0;
    do[count symbols;
        ids:asc distinct (last value flip rows) where rows[`sym]=symbols i;
        if[symbols[i] in key previous;
            ids:asc distinct ids,previous symbols i];
        .recovery.path[kind;i] set ([]id:ids);
        i+:1];
    symbols
    };

.recovery.mapIds:{[kind;symbols]
    symbols!{[k;i](get .recovery.path[k;i])`id}[kind;] each til count symbols
    };

.recovery.load:{[stamps]
    packet:get .recovery.file;
    if[not (16#packet)~md5 "c"$16_packet; :0b];
    state:-9!16_packet;
    if[not 2j~state`version; :0b];
    if[not first[stamps]~first state`stamps; :0b];
    if[not all (1_state`stamps) in 1_stamps; :0b];
    slot:state`slot;
    ti:.recovery.mapIds[slot,"t";state`tradeSyms];
    qi:.recovery.mapIds[slot,"q";state`quoteSyms];
    .rqi.tradeIndex:ti;
    .rqi.quoteIndex:qi;
    .rdb.completedReceipts:state`receipts;
    .recovery.knownTrades:state`tradeDays;
    .recovery.knownQuotes:state`quoteDays;
    .recovery.knownLate:state`late;
    .recovery.knownLateQuotes:state`lateQuotes;
    .recovery.state:state;
    1b
    };

.recovery.save:{[]
    bytes:-8!.recovery.state;
    .cfg.path["recovery/checkpoint.tmp"] set (md5 "c"$bytes),bytes;
    / Rename within the same directory, including when the data root has spaces.
    previous:system "cd";
    system "cd ",1_string .recovery.root;
    @[system;"r checkpoint.tmp checkpoint";
        {[directory;error]system "cd ",directory;'error}[previous;]];
    system "cd ",previous;
    ::
    };

.recovery.start:{[]
    stamps:.recovery.stamps[];
    .recovery.knownTrades:`date$();
    .recovery.knownQuotes:`date$();
    .recovery.knownLate:`symbol$();
    .recovery.knownLateQuotes:`symbol$();
    covered:();
    slot:"a";
    if[`checkpoint in key .recovery.root;
        if[@[.recovery.load;stamps;{0b}];
            old:.recovery.state;
            if[stamps~old`stamps;
                -1 "Restored mapped archive indexes";
                : ::];
            / Never overwrite a mapped column while extending the index.
            slot:$["a"~old`slot;"b";"a"];
            covered:old`covered]];

    .rdb.restoreArchives[];
    .rdb.restoreQuoteArchives[];
    ts:.recovery.writeIds[slot,"t";.rqi.archivedKeys;.rqi.tradeIndex];
    qs:.recovery.writeIds[slot,"q";.rqi.archivedQuoteKeys;.rqi.quoteIndex];
    after:.recovery.stamps[];
    if[not (1_stamps)~1_after; '"Archives changed during recovery"];
    .recovery.state:`version`stamps`slot`tradeSyms`quoteSyms`receipts`covered`tradeDays`quoteDays`late`lateQuotes!
        (2j;after;slot;ts;qs;.rdb.completedReceipts;covered;
         `date$ {x`day} each .rdb.completedReceipts;.quoteArchive.days[];
         .late.files[];.quoteArchive.lateFiles[]);
    .recovery.save[];
    if[not .recovery.load[after]; '"Recovery index readback failed"];
    .rqi.archivedKeys:0#.rqi.archivedKeys;
    .rqi.archivedQuoteKeys:0#.rqi.archivedQuoteKeys;
    -1 "Built mapped archive indexes";
    ::
    };

/ Bound memory use even when a closed journal spans several gigabytes.
.recovery.digest:{[path]
    size:hcount path;
    pos:0j;
    hashes:0x;
    while[pos<size;
        n:8388608 & size-pos;
        chunk:read1 (path;pos;n);
        if[n<>count chunk; '"Short read of closed journal"];
        hashes,:md5 "c"$chunk;
        pos+:n];
    md5 "c"$hashes
    };

/ Only an entirely archived closed journal is eligible. A duplicate of a
/ still-live row is not proof of archival. Always replay the active prefix.
.recovery.replay:{[path;limit;closed]
    if[closed;
        token:(path;limit;.recovery.digest[path]);
        if[any token~/:.recovery.state`covered;
            -1 "Skipped verified journal ",string path;
            :0j]];
    .rqi.archiveHits:0j;
    actual:-11!(limit;path);
    if[actual<>limit; '"Incomplete journal replay"];
    if[closed & actual=.rqi.archiveHits;
        .recovery.state[`covered],:enlist token;
        .recovery.save[]];
    actual
    };
