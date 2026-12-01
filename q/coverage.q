/ Coverage inferred from collector lifecycle logs, not proof of complete delivery.
.coverage.root:hsym `$ (system "cd"),"/data/gaps";
.coverage.empty:([] startTime:`timestamp$();endTime:`timestamp$());

.coverage.timestamp:{[text]
    if[not 10h=type text;'"Expected a UTC timestamp string"];
    stamp:$[text like "*+00:00";-6_text;
        text like "*Z";-1_text;'"Expected UTC timestamp suffix"];
    result:"P"$ssr[stamp;"T";"D"];
    if[null result;'"Invalid coverage timestamp"];
    result
    };

/ Only restored-to-disconnected intervals are known; an open gap never expires.
/ Snapshot time bounds the final, currently connected interval.
.coverage.read:{[path;symbol;snapshotTime]
    raw:@[read1;path;{0x}];
    if[0=count raw;:.coverage.empty];
    / A writer may be midway through an append. Fail closed until the next read.
    if[0x0a<>last raw;:.coverage.empty];
    lines:-1_"\n" vs "c"$raw;
    result:.coverage.empty;
    opened:"";
    connected:0Np;
    previous:0Np;
    j:0;
    do[count lines;
        line:lines j;
        j+:1;
        if[count line;
            event:.j.k line;
            if[not 99h=type event;'"Invalid gap log object"];
            if[not all `exchange`symbol`event`gap_id in key event;
                '"Missing gap event fields"];
            if[("kraken"~event`exchange)&(string symbol)~event`symbol;
                kind:event`event;
                if[not kind in ("gap_opened";"subscription_restored");
                    '"Unknown gap event"];
                id:event`gap_id;
                if[(not 10h=type id)|0=count id;'"Invalid gap identity"];
                field:$[kind~"gap_opened";`detected_at;`restored_at];
                at:.coverage.timestamp[event field];
                if[(not null previous)&at<previous;'"Gap log is out of order"];
                if[at>snapshotTime;'"Gap log is newer than snapshot"];
                previous:at;
                if[kind~"gap_opened";
                    if[count opened;'"Gap opened before previous restoration"];
                    stop:at;
                    if[not `last_message_at in key event;'"Missing last message field"];
                    lastMessage:event`last_message_at;
                    if[not 0n~lastMessage;
                        stop:.coverage.timestamp[lastMessage];
                        if[stop>at;'"Last message follows disconnect"]];
                    if[not null connected;
                        / No last-message evidence after a restart: discard this span.
                        if[0n~lastMessage;stop:connected];
                        if[stop>connected;result,:enlist (connected;stop)]];
                    connected:0Np;
                    opened:id];
                if[kind~"subscription_restored";
                    if[(0=count opened)|not opened~id;'"Unmatched restoration"];
                    connected:at;
                    opened:""]]]];
    if[not null connected;
        if[snapshotTime>connected;result,:enlist (connected;snapshotTime)]];
    result
    };

/ Require one uninterrupted covered interval to contain the entire window.
.coverage.windowMask:{[intervals;starts;ends;inclusiveEnd]
    good:count[starts]#0b;
    j:0;
    do[count intervals;
        intervalStart:(intervals`startTime)j;
        intervalEnd:(intervals`endTime)j;
        fitsEnd:$[inclusiveEnd;ends<intervalEnd;ends<=intervalEnd];
        good:good|((not null starts)&(not null ends)&
            (starts>=intervalStart)&(ends>=starts)&fitsEnd);
        j+:1];
    good
    };

.coverage.apply:{[rows;quoteIntervals;tradeIntervals]
    times:rows`predictionTime;
    / Include the selected initial quote, even if it predates the first grid point.
    quoteStarts:60 xprev rows`quoteReceiveTime;
    quoteOK:.coverage.windowMask[quoteIntervals;quoteStarts;times;1b];
    tradeOK:.coverage.windowMask[tradeIntervals;times-0D00:01:00;times;0b];
    work:update quoteCoverage:quoteOK,tradeCoverage:tradeOK from rows;
    work:update
        priceHistoryReady:priceHistoryReady&quoteCoverage,
        tradeHistoryReady:tradeWindowFull&tradeCoverage
        from work;
    work:update
        momentum60sBps:?[priceHistoryReady;momentum60sBps;0n],
        volatility60sBps:?[priceHistoryReady;volatility60sBps;0n],
        tradeCount60s:?[tradeHistoryReady;tradeCount60s;0Nj],
        volume60s:?[tradeHistoryReady;volume60s;0n],
        tradeIntensity60s:?[tradeHistoryReady;tradeIntensity60s;0n],
        vwap60s:?[tradeHistoryReady;vwap60s;0n],
        featuresReady:priceHistoryReady&tradeHistoryReady
        from work;
    work
    };
