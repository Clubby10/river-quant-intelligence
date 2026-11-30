/ Load the function used to append trade update instructions
\l q/journal.q

/ File location and expected scalar types in schema order
.tp.logPath:hsym `$ (system "cd"), "/data/tp/trades.log"
.tp.expectedTypes:-12 -12 -11 -9 -9 -7h;

/ Validate, log, then publish a trade update
.tp.acceptTrade:{[row]
    if[not .tp.expectedTypes~type each row;
        '"Invalid trade row types"];
        
    .rqi.appendTrade[.tp.logHandle;row];
    .tp.logCount+:1;
    .tp.publishTrade[row];
    
    1b
    };

/ Initialize or reopen the journal and recover its message count
.tp.openJournal:{[]
    if[not `trades.log in key `:data/tp;
        .tp.logPath set ()];

    .tp.logCount:-11!(-2;.tp.logPath);

    if[not -7h=type .tp.logCount;
        '"Journal has an invalid tail; recovery required"];

    .tp.logHandle:hopen .tp.logPath;
    ::
    };

@[.tp.openJournal;::;{[error]
    -2 "Ticketplant startup failed: ",error;
    exit 1
    }];

/ Connectiosn that should receive future trade updates
.tp.subscribers:`int$();

/ Return journal files in replay order, each with a captured message limit
.tp.replayPlan:{[]
    ([]logCount:enlist .tp.logCount;logPath:enlist .tp.logPath)
    };

/ Register the caller and return its replay bound 
.tp.subscribe:{[]
    if[0=.z.w; '"Subscribe through an IPC connection"];

    plan:.tp.replayPlan[];
    
    .tp.subscribers:distinct .tp.subscribers,.z.w;
    
    plan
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
.tp.publishTrade:{[row]
    .tp.sendTrade[;row] each .tp.subscribers;
    ::
    };

/ Queue a rollover market on the requesting subscriber update stream
.tp.requestBoundary:{[day]
    if[not .z.w in .tp.subscribers;
        '"Boundary requests require a registered subscriber"];
        
    if[not -14h=type day; '"Expected a date atom"];
    if[null day; '"Date must not be null"];
    if[day>=.z.d; '"Choose a completed UTC day"];
    
    (neg .z.w)(`.rdb.freezeDay;day;.tp.logCount;.tp.logPath);
    
    1b
    };