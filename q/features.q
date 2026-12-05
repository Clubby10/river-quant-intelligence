\l q/coverage.q

/ Calculate market measurments from validated quote observations
.features.quoteMetrics:{[rows]
    enriched:update 
        mid:0.5*(bid + ask),
        spread:ask-bid
        from rows;
        
    update
        spreadBps:10000f*(spread%mid),
        bookImbalance:(bidSize-askSize)%(bidSize+askSize)
        from enriched
    };

/ Read a receive time interval from the running RDB
.features.rdbQuoteMetrics:{[connection;symbol;startTime;endTime]
    rows:connection(
        {[requestedSym;windowStart;windowEnd]
            select from quotes
            where sym=requestedSym,
                receiveTime>=windowStart,
                receiveTime<windowEnd
            };
        symbol;
        startTime;
        endTime
    );
    
    rows:`receiveTime xasc rows;
    
    .features.quoteMetrics[rows]
    };

/ Build one prediction timestamp per second in [startTime;endTime).
.features.secondGrid:{[symbol;startTime;endTime]
    step:0D00:00:01;

    if[not all -12h=type each (startTime;endTime);
        '"Expected timestamp boundaries"];

    if[any null (startTime;endTime);
        '"Boundaries must not be null"];

    if[endTime<=startTime;
        '"End must be after start"];

    if[not (startTime;endTime)~step xbar (startTime;endTime);
        '"Boundaries must be whole seconds"];

    n:`long$((endTime-startTime) div step);

    ([] 
        sym:n#symbol;
        predictionTime:startTime+step*til n
        )
    };

/ Match each prediction timestamp to its latest received quote
.features.sampleQuotes:{[grid;rows;maxQuoteAge]
    source:select
        sym,
        predictionTime:receiveTime,
        quoteReceiveTime:receiveTime,
        eventTime,
        mid,
        spreadBps,
        bookImbalance
        from rows;
        
    source:`sym`predictionTime xasc source;
    
    sampled:aj[`sym`predictionTime;grid;source];
    
    sampled:update
        quoteAge:predictionTime-quoteReceiveTime
        from sampled;
        
    update
        quoteFresh:(not null quoteReceiveTime)&
            (quoteAge<=maxQuoteAge)
        from sampled
    };

/ Build second level quote features from the running RDB
.features.rdbSecondFeatures:{[connection;symbol;startTime;endTime;maxQuoteAge]
    if[not -16h=type maxQuoteAge;
        '"Expected a timespan for maxQuoteAge"];
        
    if[(null maxQuoteAge) |maxQuoteAge<=0D00:00:00;
        '"maxQuoteAge must be positive"];
        
    grid:.features.secondGrid[symbol;startTime;endTime];
    
    rows:.features.rdbQuoteMetrics[connection;symbol;startTime-maxQuoteAge;endTime];
    
    .features.sampleQuotes[grid;rows;maxQuoteAge]
    };

/ Calculate trailing price features for one symbol
.features.rollingQuoteFeatures:{[rows]
    if[0=count rows;
        '"Expected second-level rows"];
        
    if[1<>count distinct rows`sym;
        '"Expected one symbol"];
        
    rows:`predictionTime xasc rows;
    
    if[not all 0D00:00:01=1_deltas rows`predictionTime;
        '"Expected consecutive one-second rows"];
        
    work:update
        usableMid:?[quoteFresh;mid;0n]
        from rows;
        
    work:update
        return1sBps:10000f*((usableMid%(prev usableMid))-1f),
        priceHistoryReady:61=61 msum `long$not null usableMid
        from work;
        
    work:update
        momentum60sBps:?[priceHistoryReady;
            10000f*((usableMid%(60 xprev usableMid))-1f);
            0n],
        volatility60sBps:?[priceHistoryReady;
            60 mdev return1sBps;
            0n]
        from work;
        
    delete usableMid from work
    };

/ Read warm up history, calculate features, then return the requested interval
.features.rdbRollingFeatures:{[connection;symbol;startTime;endTime;maxQuoteAge]
    if[endTime<=startTime;
        '"End must be after start"];
        
    historyStart:startTime-0D00:01:00;
    
    seconds:.features.rdbSecondFeatures[connection;symbol;historyStart;endTime;maxQuoteAge];
    
    enriched:.features.rollingQuoteFeatures[seconds];
    
    select from enriched
        where predictionTime>=startTime
    };

/ Input must be a consecutive single-symbol timeline, checked by rollingQuoteFeatures.
/ At t, each bucket contains recorded trades received in [t-1s;t).
.features.tradeFeatures:{[seconds;tradeRows]
    step:0D00:00:01;
    totals:select
        tradeCount1s:count i,
        volume1s:sum size,
        notional1s:sum price*size
        by sym,predictionTime:step+step xbar receiveTime
        from tradeRows;
    work:seconds lj totals;
    work:update
        tradeCount1s:0^tradeCount1s,
        volume1s:0f^volume1s,
        notional1s:0f^notional1s
        from work;
    work:update
        tradeWindowFull:i>=59,
        tradeCount60s:60 msum tradeCount1s,
        volume60s:60 msum volume1s,
        notional60s:60 msum notional1s
        from work;
    work:update
        tradeCount60s:?[tradeWindowFull;tradeCount60s;0Nj],
        volume60s:?[tradeWindowFull;volume60s;0n],
        notional60s:?[tradeWindowFull;notional60s;0n]
        from work;
    work:update
        tradeIntensity60s:tradeCount60s%60f,
        vwap60s:?[tradeWindowFull&(volume60s>0f);
            notional60s%volume60s;0n]
        from work;
    delete notional1s,notional60s from work
    };

/ Validate the inputs shared by live and historical feature builders.
.features.checkMarketWindow:{[symbol;startTime;endTime;maxQuoteAge]
    if[not -11h=type symbol;
        '"Expected a symbol atom"];

    if[null symbol;
        '"Symbol must not be empty"];

    if[not all -12h=type each (startTime;endTime);
        '"Expected timestamp boundaries"];

    if[any null (startTime;endTime);
        '"Boundaries must not be null"];

    if[endTime<=startTime;
        '"End must be after start"];

    if[not (startTime;endTime)~0D00:00:01 xbar (startTime;endTime);
        '"Boundaries must be whole seconds"];

    if[not -16h=type maxQuoteAge;
        '"Expected a timespan for maxQuoteAge"];

    if[(null maxQuoteAge)|maxQuoteAge<=0D00:00:00;
        '"maxQuoteAge must be positive"];

    ::
    };

/ Build features from a packet containing raw quote and trade tables.
.features.marketFromRows:{[packet;symbol;startTime;endTime;maxQuoteAge]
    .features.checkMarketWindow[
        symbol;startTime;endTime;maxQuoteAge];

    historyStart:startTime-0D00:01:00;
    firstQuote:historyStart-maxQuoteAge;
    firstTrade:historyStart-0D00:00:01;
    tradeStop:endTime-0D00:00:01;

    qrows:packet`quotes;
    trows:packet`trades;

    qrows:select from qrows
        where sym=symbol,
            receiveTime>=firstQuote,
            receiveTime<endTime;

    trows:select from trows
        where sym=symbol,
            receiveTime>=firstTrade,
            receiveTime<tradeStop;

    grid:.features.secondGrid[symbol;historyStart;endTime];

    seconds:.features.sampleQuotes[
        grid;
        .features.quoteMetrics[qrows];
        maxQuoteAge];

    seconds:.features.rollingQuoteFeatures[seconds];

    enriched:.features.tradeFeatures[seconds;trows];

    quotePath:.Q.dd[.coverage.root;`quote_gaps.jsonl];
    tradePath:.Q.dd[.coverage.root;`exchange_gaps.jsonl];

    quoteCoverage:.coverage.read[quotePath;symbol;.z.p];
    tradeCoverage:.coverage.read[tradePath;symbol;.z.p];

    enriched:.coverage.apply[
        enriched;
        quoteCoverage;
        tradeCoverage];

    select from enriched where predictionTime>=startTime
    };

/ Capture both feeds in one RDB request, then use shared calculations.
.features.rdbMarketFeatures:{[connection;symbol;startTime;endTime;maxQuoteAge]
    .features.checkMarketWindow[
        symbol;startTime;endTime;maxQuoteAge];

    historyStart:startTime-0D00:01:00;

    packet:connection (
        {[s;firstQuote;firstTrade;stop]
            qrows:select from quotes
                where sym=s,
                    receiveTime>=firstQuote,
                    receiveTime<stop;

            trows:select from trades
                where sym=s,
                    receiveTime>=firstTrade,
                    receiveTime<stop-0D00:00:01;

            `quotes`trades!(qrows;trows)
            };
        symbol;
        historyStart-maxQuoteAge;
        historyStart-0D00:00:01;
        endTime);

    .features.marketFromRows[
        packet;
        symbol;
        startTime;
        endTime;
        maxQuoteAge]
    };