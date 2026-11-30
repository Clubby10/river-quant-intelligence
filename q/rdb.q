\l q/schema.q
\l q/updates.q

.rdb.tp:0Ni;

/ Stop if the ticketplant connect is lost
.z.pc:{[handle]
    if[handle=.rdb.tp;
        -2 "Tickerplany connection lost; restart the RDB to recover";
        exit 1];
        ::
        };

/ Only one rollover snapshot may be pending or ready at a time
.rdb.boundary:`state`day`logCount`logPath!(`idle;0Nd;0Nj;`);
.rdb.frozenTrades:0#trades;
.rdb.lastCompleted:();

/ Capture the completed day when it ordered TP marker arrived
.rdb.freezeDay:{[day;logCount; logPath]
    if[.z.w<>.rdb.tp;
        '"Boundary marker must come from the tickerplant"];
        
    if[not `pending=.rdb.boundary`state;
        '"No boundary request is pending"];
    
    if[day<>.rdb.boundary`day;
        '"Boundary datemismatch"];
        
    .rdb.frozenTrades:select from trades where (`date$eventTime)=day;
    
    .rdb.boundary:`state`day`logCount`logPath!
        (`ready;day;logCount;logPath);
        
    ::
    };

/ Request a boundary, preserving any exisitng request for the same day
.rdb.beginDay:{[day]
    if[not -14h=type day; '"Expected a date atom"];
    if[null day; '"Date must not be null"];
    if[day>=.z.d; '"Choose a completed UTC day"];
    
    if[not `idle=.rdb.boundary`state;
        if[day<>.rdb.boundary`day;
            '"Another rollover day is already active"];
        :.rdb.boundary];
        
    .rdb.boundary:`state`day`logCount`logPath!
        (`pending;day;0Nj;`);
        
    @[.rdb.tp;(`.tp.requestBoundary;day);{[error]
        .rdb.boundary[`state]:`error;
        'error
        }];
        
    .rdb.boundary
    };

/ Supply only a ready, froen snapshot to the historical exporter
.rdb.readFrozenDay:{[day]
    if[not `ready=.rdb.boundary`state;
        '"Rollover snapshot is not ready"];
        
    if[day<>.rdb.boundary`day;
        '"Requested date does not match frozen snapshot"];
        
    .rdb.frozenTrades
    };

/ Release a snapshot after the exporter confirms publication
.rdb.completeDay:{[receipt]
    if[not 99h=type receipt;
        '"Expected a completion dictionary"];
    if[not `day`logCount`logPath`rows~key receipt;
        '"Unexpected completion fields"];

    if[`idle=.rdb.boundary`state;
        if[receipt~.rdb.lastCompleted; :receipt];
        '"No matching rollover is active"];

    if[not `ready=.rdb.boundary`state;
        '"Rollover snapshot is not ready"];

    expected:`day`logCount`logPath`rows!
        (.rdb.boundary`day;.rdb.boundary`logCount;
         .rdb.boundary`logPath;count .rdb.frozenTrades);

    if[not receipt~expected;
        '"Completion does not match active snapshot"];

    archivedKeys:select sym,tradeId from .rdb.frozenTrades;
    liveKeys:select sym,tradeId from trades;

    remaining:trades where not liveKeys in archivedKeys;
    remembered:distinct .rqi.archivedKeys,archivedKeys;

    .rqi.archivedKeys:remembered;
    trades::remaining;

    .rdb.lastCompleted:receipt;
    .rdb.frozenTrades:0#trades;
    .rdb.boundary:`state`day`logCount`logPath!
        (`idle;0Nd;0Nj;`);

    receipt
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