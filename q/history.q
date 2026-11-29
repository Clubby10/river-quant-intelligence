/ Load this file in a separate export process
.history.root:hsym `$ (system "cd"),"/data/hdb";

/ Read a snapshot of one UTC event date from the RDB
.history.readDay:{[day]
    connection:hopen `:localhost:5001;
    
    rows:@[connection;
        ({[d] select from trades where (`date$eventTime)=d}; day);
        {[h;error]
            @[hclose;h;{::}];
            'error
            }[connection;]];
            
    hclose connection;
    rows
    };

/ Write one completed day, refusing to replace an exisiting partition
.history.exportDay:{[day]
    if[not -14h=type day; '"Expected a date atom"];
    if[null day; '"Date mut not be null"];
    if[day>=.z.d; '"Choose a complete UTC day"];
    
    if[(`$string day) in key .history.root;
        '"Date partition already exisits"];
        
    trades::.history.readDay[day];
    
    if[0=count trades; '"No trades fro this date"];
    
    trades::`sym`eventTime`tradeId xasc trades;
    
    .Q.dpft[.history.root;day;`sym;`trades];    
    
    count trades
    };