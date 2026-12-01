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
        '"Expected a timespan for maxQuotaeAge"];
        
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