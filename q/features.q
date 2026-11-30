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