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

/ Read back a staged table and compare every value with its source
.history.verifyStage:{[stageName;rows]
    partitionPath:.Q.dd[.history.root;stageName];
    tablePath:.Q.dd[.Q.dd[partitionPath; `trades];`];
    
    saved:get tablePath;
    saved:select from saved;
    
    expected:.Q.en[.history.root;rows];
    saved:(cols expected) xcols saved;

    if[not expected~saved;
        '"Staged partition does not match source rows"];
        
    count saved
    };

/ Stafe one completed day without publishing it to the HDB
.history.stageDay:{[day]
    if[not -14h=type day; '"Expected a date atom"];
    if[null day; '"Date must not be null"];
    if[day>=.z.d; '"Choose a completed UTC day"];
    
    dateName:`$string day;
    stageName:`$string[day],"$";
    
    if[dateName in key .history.root;
        '"Date partition already exisits"];
        
    if[stageName in key .history.root;
        '"Staging directory already exists; inspect before retrying"];
        
    trades::.history.readDay[day];
    
    if[0=count trades; '"No trades for this date"];
    
    trades::`sym`eventTime`tradeId xasc trades;
    
    .Q.dpft[.history.root;stageName;`sym;`trades];
    
    verified:.history.verifyStage[stageName;trades];
    
    `day`path`rows!(day;.Q.dd[.history.root;stageName];verified)
    };