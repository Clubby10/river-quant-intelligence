/ Load this file in a separate export process
.history.root:hsym `$ (system "cd"),"/data/hdb";

/ Read a snapshot of one UTC event date from the RDB
.history.readSnapshot:{[day]
    connection:hopen `:localhost:5001;
    
    snapshot:@[connection;
        ({[d]
            rows:.rdb.readFrozenDay[d];
            `boundary`rows!(.rdb.boundary;rows)
            };day);
        {[h;error]
            @[hclose;h;{::}];
            'error
            }[connection;]];
            
    hclose connection;
    snapshot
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

/ Persist the boundary and checksums after succesful verification
.history.saveReady:{[stageName;boundary;rowCount]
    partitionPath:.Q.dd[.history.root;stageName];
    tablePath:.Q.dd[partitionPath;`trades];
    
    files:`.d`eventTime`receiveTime`sym`price`size`tradeId;
    paths:.Q.dd[tablePath;] each files;
    checksums:files!{md5 "c"$read1 x} each paths;
    
    symbols:get .Q.dd[.history.root;`sym];
    
    manifest:`version`day`logCount`logPath`rows`checksums`symbols!
        (1j;boundary`day;boundary`logCount;boundary`logPath;
         rowCount;checksums;symbols);
         
    (.Q.dd[partitionPath;`$"rollover$"]) set manifest;
    
    manifest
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
        
    snapshot:.history.readSnapshot[day];
    trades::snapshot`rows;
    
    if[0=count trades; '"No trades for this date"];
    
    trades::`sym`eventTime`tradeId xasc trades;
    
    .Q.dpft[.history.root;stageName;`sym;`trades];
    
    verified:.history.verifyStage[stageName;trades];
    .history.saveReady[stageName;snapshot`boundary;verified];
    
    `day`path`rows!(day;.Q.dd[.history.root;stageName];verified)
    };