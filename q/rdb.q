\l q/schema.q
\l q/updates.q

.rdp.tp:0Ni;

/ Stop if the ticketplant connect is lost
.z.pc:{[handle]
    if[handle=.rdb.tp;
        -2 "Tickerplany connection lost; restart the RDB to recover";
        exit 1];
        ::
        };

/ Subscribe, replay the captured journal prefix, then accept live updates
.rdb.start:{[]
    .rdb.tp:hopen `:localhost:5010;
    .rdb.recovery:.rdb.tp ".tp.subscribe[]";

    .rdb.replayed:-11!.rdb.recovery;
    
    if[.rdb.replayed<>first .rdb.recovery;
        '"Incomplete journal replay"];
        
    -1 "RDB recovered ",string[.rdb.replayed]," journal events";
    ::
    };

@[.rdb.start;::;{[error]
    -2 "RDB startup failed: ",error;
    exit 1
    }];