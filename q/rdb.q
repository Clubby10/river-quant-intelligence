\l q/schema.q
\l q/updates.q
\l q/archive.q
\l q/quote_archive.q
\l q/recovery.q

.rdb.tp:0Ni;

/ Stop if the ticketplant connect is lost
.z.pc:{[handle]
    if[handle=.rdb.tp;
        -2 "Tickerplany connection lost; restart the RDB to recover";
        exit 1];
        ::
        };

/ Only one rollover snapshot may be pending or ready at a time
.rdb.boundary:`state`day`logCount`logPath!(`idle;0Nd;0Nj;`);
.rdb.frozenTrades:0#trades;
.rdb.completedReceipts:();

/ Capture the completed day when it ordered TP marker arrived
.rdb.freezeDay:{[day;logCount; logPath]
    if[.z.w<>.rdb.tp;
        '"Boundary marker must come from the tickerplant"];
        
    if[not `pending=.rdb.boundary`state;
        '"No boundary request is pending"];
    
    if[day<>.rdb.boundary`day;
        '"Boundary datemismatch"];
        
    .rdb.frozenTrades:select from trades where (`date$eventTime)=day;
    
    .rdb.boundary:`state`day`logCount`logPath!
        (`ready;day;logCount;logPath);
        
    ::
    };

/ Request a boundary, preserving any exisitng request for the same day
.rdb.beginDay:{[day]
    if[not -14h=type day; '"Expected a date atom"];
    if[null day; '"Date must not be null"];
    if[day>=.z.d; '"Choose a completed UTC day"];

    if[day in {x`day} each .rdb.completedReceipts;
        '"Date is already archived"];
    
    if[not `idle=.rdb.boundary`state;
        if[day<>.rdb.boundary`day;
            '"Another rollover day is already active"];
        :.rdb.boundary];
        
    .rdb.boundary:`state`day`logCount`logPath!
        (`pending;day;0Nj;`);
        
    @[.rdb.tp;(`.tp.requestBoundary;day);{[error]
        .rdb.boundary[`state]:`error;
        'error
        }];
        
    .rdb.boundary
    };

/ Supply only a ready, froen snapshot to the historical exporter
.rdb.readFrozenDay:{[day]
    if[not `ready=.rdb.boundary`state;
        '"Rollover snapshot is not ready"];
        
    if[day<>.rdb.boundary`day;
        '"Requested date does not match frozen snapshot"];
        
    .rdb.frozenTrades
    };

/ Release a snapshot after the exporter confirms publication
.rdb.completeDay:{[receipt]
    if[not 99h=type receipt;
        '"Expected a completion dictionary"];
    if[not `day`logCount`logPath`rows~key receipt;
        '"Unexpected completion fields"];

    if[`idle=.rdb.boundary`state;
        if[any receipt~/:.rdb.completedReceipts;
            :receipt];

        .rdb.restoreArchives[];

        if[not any receipt~/:.rdb.completedReceipts;
            '"No matching published rollover exists"];

        liveKeys:select sym,tradeId from trades;
        trades::update `g#tradeId from (trades where not liveKeys in .rqi.archivedKeys);

        :receipt];

        if[not `ready=.rdb.boundary`state;
        '"Rollover snapshot is not ready"];

    expected:`day`logCount`logPath`rows!
        (.rdb.boundary`day;.rdb.boundary`logCount;
         .rdb.boundary`logPath;count .rdb.frozenTrades);

    if[not receipt~expected;
        '"Completion does not match active snapshot"];

    archivedKeys:select sym,tradeId from .rdb.frozenTrades;
    liveKeys:select sym,tradeId from trades;

    remaining:trades where not liveKeys in archivedKeys;
    remembered:distinct .rqi.archivedKeys,archivedKeys;

    .rqi.archivedKeys:update `g#tradeId from remembered;
    trades::update `g#tradeId from remaining;

    .rdb.completedReceipts,:enlist receipt;
    .rdb.frozenTrades:0#trades;
    .rdb.boundary:`state`day`logCount`logPath!
        (`idle;0Nd;0Nj;`);

    receipt
    };

/ Remove precisely the identities in a verified published late batch
.rdb.completeLate:{[name]
    if[not `idle=.rdb.boundary`state;
        '"Finish the active rollover before late cleanup"];

    if[name in .recovery.knownLate; :0j];
    if[not name in .late.files[];
        '"Late batch has not been published"];

    rows:.late.read[name];
    archived:select sym,tradeId from rows;
    live:select sym,tradeId from trades;

    remaining:trades where not live in archived;
    remembered:distinct .rqi.archivedKeys,archived;

    .rqi.archivedKeys:update `g#tradeId from remembered;
    trades::update `g#tradeId from remaining;

    count rows
    };

/ Rebuild archive exclusion from verified published partitions
.rdb.restoreArchives:{[]
    entries:key .archive.root;
    dates:"D"$string each entries;

    published:entries where not null dates;
    days:dates where not null dates;

    archived:select sym, tradeId from 0#trades;
    receipts:.rdb.completedReceipts;
    fresh:where not days in .recovery.knownTrades;
    published:published fresh;
    days:days fresh;

    i:0;
    do[count published;
        day:days i;
        name:published i;

        if[not name~`$string day;
            '"Unexpected historical partiton name"];

        manifest:.archive.checkReady[name;day];

        tablePath:.Q.dd[
            .Q.dd[.Q.dd[.archive.root;name];`trades];
            `];

        saved:get tablePath;
        identities:select sym, tradeId from saved;
        identities:update sym:value sym from identities;

        archived:archived,identities;
        receipts,:enlist `day`logCount`logPath`rows#manifest;


        i+:1];

    batches:.late.files[] except .recovery.knownLate;
    i:0;
    do[count batches;
        archived:archived,select sym,tradeId from .late.read[batches i];
        i+:1];
    archived:archived,.rqi.archivedKeys;
    / Index IDs once so replay does not scan the archive for every event.
    .rqi.archivedKeys:update `g#tradeId from (distinct archived);
    .rdb.completedReceipts:receipts;

    count .rqi.archivedKeys
    };

/ Replay each captured journal prefix in the supplied order
.rdb.replayJournals:{[plan]
    if[not 98h=type plan;
        '"Expected a replay-plan table"];
    if[not `logCount`logPath~cols plan;
        '"Unexpected replay-plan columns"];
    if[0=count plan;
        '"Replay plan must include the active journal"];

    if[not 7h=type plan`logCount;
        '"Expected long journal counts"];
    if[not 11h=type plan`logPath;
        '"Expected symbol journal paths"];

    if[any null plan`logCount;
        '"Journal counts must not be null"];
    if[any (plan`logCount)<0;
        '"Journal counts must not be negative"];
    if[any null plan`logPath;
        '"Journal paths must not be null"];

    if[count[plan]<>count distinct plan`logPath;
        '"Replay plan contains duplicate journal paths"];

    replayed:0j;
    i:0;

    do[count plan;
        limit:(plan`logCount)i;
        path:(plan`logPath)i;

        actual:.recovery.replay[path;limit;i<(count plan)-1];
        replayed+:actual;
        i+:1];

    replayed
    };

.rdb.restoreQuoteArchives:{[]
    rows:.quoteArchive.newKeys[.recovery.knownQuotes;.recovery.knownLateQuotes];
    .rqi.archivedQuoteKeys:update `g#quoteId from rows;
    count .rqi.archivedQuoteKeys
    };

/ Remove only identities present in verified published rows
.rdb.releaseQuotes:{[rows]
    archived:select sym,quoteId from rows;
    live:select sym,quoteId from quotes;

    matching:quotes where live in archived;

    if[not all matching in rows;
        '"Archived quotes conflict with live rows"];

    remaining:quotes where not live in archived;
    remembered:distinct .rqi.archivedQuoteKeys,archived;

    .rqi.archivedQuoteKeys:update `g#quoteId from remembered;
    quotes::update `g#quoteId from remaining;

    count rows
    };

.rdb.completeQuoteDay:{[day]
    if[day in .recovery.knownQuotes; :0j];
    rows:.quoteArchive.readDay[day];
    .rdb.releaseQuotes[rows]
    };

.rdb.completeLateQuotes:{[name]
    if[name in .recovery.knownLateQuotes; :0j];
    if[not name in .quoteArchive.lateFiles[];
        '"Late quote batch has not been published"];

    rows:.quoteArchive.readLate[name];
    .rdb.releaseQuotes[rows]
    };

/ Subscribe, replay the captured journal prefix, then accept live updates
.rdb.start:{[]
    .recovery.start[];

    .rdb.tp:hopen .cfg.endpoint[`tp];
    .rdb.recovery:.rdb.tp ".tp.subscribe[]";

    .rdb.replayed:.rdb.replayJournals[.rdb.recovery];
    .rdb.tp ".tp.replayDone[]";
        
    -1 "RDB recovered ",string[.rdb.replayed]," journal events";
    ::
    };

@[.rdb.start;::;{[error]
    -2 "RDB startup failed: ",error;
    exit 1
    }];