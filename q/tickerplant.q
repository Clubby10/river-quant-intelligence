/ Load the function used to append trade update instructions
\l q/journal.q

/ File location and expected scalar types in schema order
.tp.logPath:`:data/tp/trades.log;
.tp.expectedTypes:-12 -12 -11 -9 -9 -7h;

/ Validate, log, then publish a trade update
.tp.acceptTrade:{[row]
    if[not .tp.expectedTypes~type each row;
        '"Invalid trade row types"];
        
    .rqi.appendTrade[.tp.logHandle;row];
    .tp.publicTrade[row];
    
    1b
    };

/ Initialize the journal only on its first start
if[not `trades.log in key `:data/tp;
    .tp.logPath set()];

.tp.logHandle:hopen .tp.logPath;

/ Connectiosn that should receive future trade updates
.tp.subscribers:`int$();

/ Register the connection making this request 
.tp.subscribe:{[]
    if[0=.z.w; '"Subscribe through an IPC connection"];
    
    .tp.subscribers:distinct .tp.subscribers,.z.w;
    
    1b
    };

/ Remove a connection from a subscriber list
.tp.removeSubscriber:{[handle]
    .tp.subscribers:.tp.subscribers except enlist handle;
    ::
    };

/ Remove subscribers when q detects their disconnect connections
.z.pc:{[handle]
    .tp.removeSubscriber[handle]
    };

/ Send one update, isolating and immediate send failures
.tp.sendTrade:{[handle;row]
    .[{[h;r] (neg h)(`.rqi.insertTrade;r); ::};
      (handle;row);
      {[h;error]
          .tp.removeSubscriber[h];
          @[hclose;h;{::}];
          -1 "Removed subscriber ",string[h],": ",error;
          ::
          }[handle;]];
    ::
    };

/ Send the update to each registered subscribers
.tp.publicTrade:{[row]
    .tp.sendTrade[;row] each .tp.subscribers;
    ::
    };