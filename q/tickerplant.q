/ Load the function used to append trade update instructions
\l q/journal.q
\l q/tp_journals.q
\l q/tp_retention.q
\l q/quote_validation.q

/ File location and expected scalar types in schema order
.tp.expectedTypes:-12 -12 -11 -9 -9 -7h;

/ Validate, log, then publish a trade update
.tp.acceptTrade:{[row]
    if[not .tp.expectedTypes~type each row;
        '"Invalid trade row types"];

    @[.tp.ensureJournalDay;::;{[error]
        -2 "Tickerplant journal switch failed: ",error;
        exit 1
        }];
        
    .rqi.appendTrade[.tp.logHandle;row];
    .tp.logCount+:1;
    .tp.publishTrade[row];
    
    1b
    };

@[.tp.openJournal;::;{[error]
    -2 "Ticketplant startup failed: ",error;
    exit 1
    }];

/ Connectiosn that should receive future trade updates
.tp.subscribers:`int$();
.tp.replayUsers:`int$();

/ Register the caller and return its replay bound 
.tp.subscribe:{[]
    if[0=.z.w; '"Subscribe through an IPC connection"];

    plan:.tp.replayPlan[];
    
    .tp.subscribers:distinct .tp.subscribers,.z.w;
    .tp.replayUsers:distinct .tp.replayUsers,.z.w;
    
    plan
    };

/ Remove a connection from a subscriber list
.tp.removeSubscriber:{[handle]
    .tp.subscribers:.tp.subscribers except enlist handle;
    .tp.replayUsers:.tp.replayUsers except enlist handle;
    ::
    };

.tp.replayDone:{[]
    if[not .z.w in .tp.subscribers;
        '"Replay acknowledgement requires a subscriber"];

    .tp.replayUsers:.tp.replayUsers except enlist .z.w;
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

/ Send a quote update, removing subscribers whose send fails
.tp.sendQuote:{[handle;row]
    .[{[h;r] (neg h)(`.rqi.insertQuote;r); ::};
      (handle;row);
      {[h;error]
          .tp.removeSubscriber[h];
          @[hclose;h;{::}];
          -1 "Removed subscriber ",string[h],": ",error;
          ::
          }[handle;]];
    ::
    };

/ Publish quotes through the existing subscriber connections
.tp.publishQuote:{[row]
    .tp.sendQuote[;row] each .tp.subscribers;
    ::
    };

/ Validate, journal, then publish
.tp.acceptQuote:{[row]
    .rqi.validateQuote[row];

    @[.tp.ensureJournalDay;::;{[error]
        -2 "Tickerplant journal switch failed: ",error;
        exit 1
        }];

    .rqi.appendQuote[.tp.logHandle;row];
    .tp.logCount+:1;
    .tp.publishQuote[row];

    1b
    };