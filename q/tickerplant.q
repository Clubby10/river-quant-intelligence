/ Load the function used to append trade update instructions
\l q/journal.q

/ File location and expected scalar types in schema order
.tp.logPath:`:data/tp/trades.log;
.tp.expectedTypes:-12 -12 -11 -9 -9 -7h;

/ Accept a correctly types trade and record its update instruction
.tp.acceptTrade:{[row]
    if[not .tp.expectedTypes~type each row;
        '"Invalid trade row types"];
        
    .rqi.appendTrade[.tp.logHandle;row];
    
    1b
    };

/ Initialize the journal only on its first start
if[not `trades.log in key `:data/tp;
    .tp.logPath set()];

.tp.logHandle:hopen .tp.logPath;