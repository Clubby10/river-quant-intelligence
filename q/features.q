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