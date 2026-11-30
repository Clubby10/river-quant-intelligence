/ Archive identities retained for duplicate detection in this process
.rqi.archivedKeys:select sym, tradeId from 0#trades;

/ Insert a trade unless its symbol and trade ID already exist
.rqi.insertTrade:{[row]
    if[any ((.rqi.archivedKeys`sym)=row 2)&((.rqi.archivedKeys`tradeId)=row 5); :0j];
    
    if[any ((trades`sym)=row 2) & ((trades`tradeId)=row 5); :0j];

    `trades insert row;
    1j
    };