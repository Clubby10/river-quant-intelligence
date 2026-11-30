\l q/quote_validation.q

/ Archive identities retained for duplicate detection in this process
.rqi.archivedKeys:select sym, tradeId from 0#trades;

/ Insert a trade unless its symbol and trade ID already exist
.rqi.insertTrade:{[row]
    if[any ((.rqi.archivedKeys`sym)=row 2)&((.rqi.archivedKeys`tradeId)=row 5); :0j];
    
    if[any ((trades`sym)=row 2) & ((trades`tradeId)=row 5); :0j];

    `trades insert row;
    1j
    };

/ Separate archive identities for quotes
.rqi.archivedQuoteKeys:select sym,quoteId from 0#quotes;

/ Insert an observation once, preserving its original stored fields
.rqi.insertQuote:{[row]
    .rqi.validateQuote[row];

    if[any
        ((.rqi.archivedQuoteKeys`sym)=row 2)&
        ((.rqi.archivedQuoteKeys`quoteId)=row 7);
        :0j];

    existing:select from quotes
        where sym=row 2,quoteId=row 7;

    if[count existing;
        if[not row~first flip value flip existing;
            '"Conflicting quote identity"];
        :0j];

    `quotes insert row;
    1j
    };