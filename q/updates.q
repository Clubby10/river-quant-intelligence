\l q/quote_validation.q

trades:update `g#tradeId from trades;
quotes:update `g#quoteId from quotes;

/ Historical IDs are mapped from disk. Newly published IDs stay in the delta.
.rqi.tradeIndex:(`symbol$())!();
.rqi.quoteIndex:(`symbol$())!();
.rqi.archiveHits:0j;
.rqi.contains:{[idx;s;id]
    if[not s in key idx; :0b];
    ids:idx s;
    pos:ids bin id;
    (pos>=0)&id=ids pos
    };

.rqi.archivedKeys:select sym, tradeId from 0#trades;

/ Insert a trade unless its symbol and trade ID already exist
.rqi.insertTrade:{[row]
    if[.rqi.contains[.rqi.tradeIndex;row 2;row 5];
        .rqi.archiveHits+:1; :0j];
    if[count select from .rqi.archivedKeys where tradeId=row 5,sym=row 2;
        .rqi.archiveHits+:1; :0j];
    
    if[count select from trades where tradeId=row 5,sym=row 2; :0j];

    `trades insert row;
    1j
    };

/ Separate archive identities for quotes
.rqi.archivedQuoteKeys:select sym,quoteId from 0#quotes;

/ Insert an observation once, preserving its original stored fields
.rqi.insertQuote:{[row]
    .rqi.validateQuote[row];

    if[.rqi.contains[.rqi.quoteIndex;row 2;row 7];
        .rqi.archiveHits+:1; :0j];
    if[count select from .rqi.archivedQuoteKeys where quoteId=row 7,sym=row 2;
        .rqi.archiveHits+:1; :0j];

    existing:select from quotes
        where quoteId=row 7,sym=row 2;

    if[count existing;
        if[not row~first flip value flip existing;
            '"Conflicting quote identity"];
        :0j];

    `quotes insert row;
    1j
    };