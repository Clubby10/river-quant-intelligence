/ Insert a trade unless its symbol and trade ID already exist
.rqi.insertTrade:{[row]
    if[any ((trades`sym)=row 2)&((trades`tradeId)=row 5); :0j];
    `trades insert row;
    1j
    };