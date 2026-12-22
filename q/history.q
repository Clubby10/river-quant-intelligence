/ Load this file in a separate export process
\l q/archive.q

.history.root:.archive.root

/ Read a snapshot of one UTC event date from the RDB
.history.readSnapshot:{[day]
    connection:hopen .cfg.endpoint[`rdb];
    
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
         
    (.Q.dd[tablePath;`$".rollover"]) set manifest;
    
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
    
    trades::`sym`eventTime`tradeId xasc trades;
        
    .Q.dpft[.history.root;stageName;`sym;`trades];
    
    verified:.history.verifyStage[stageName;trades];
    .history.saveReady[stageName;snapshot`boundary;verified];
    
    `day`path`rows!(day;.Q.dd[.history.root;stageName];verified)
    };

/ Rename within the HDB root and restore the working dir
.history.renamePartition:{[sourceName; targetName]
    previous:system "cd";
    system "cd ",1_string .history.root;
    
    @[system;"r ",string[sourceName]," ",string targetName;
        {[directory;error]
            system "cd ",directory;
            'error
            }[previous;]];
            
    system "cd ",previous;
    };

/ Publish a verified partition, or verify an already-published retry
.history.publishDay:{[day]
    if[not -14h=type day; '"Expected a date atom"];
    if[null day; '"Date must not be null"];
    if[day>=.z.d; '"Choose a completed UTC day"];

    dateName:`$string day;
    stageName:`$string[day],"$";

    entries:key .history.root;
    staged:stageName in entries;
    published:dateName in entries;

    if[staged & published;
        '"Both staged and published partitions exist; inspect before retrying"];
    if[not staged|published;
        '"No staged or published partition exists"];

    partitionName:$[published;dateName;stageName];
    manifest:.archive.checkReady[partitionName;day];

    if[not published;
        .history.renamePartition[stageName;dateName]];

    `state`day`path`rows`logCount!
        (`published;day;.Q.dd[.history.root;dateName];
         manifest`rows;manifest`logCount)
    };

/ Verify publication before asking the RDB to release its snapshot
.history.completeDay:{[day]
    if[not -14h=type day; '"Expected a date atom"];
    if[null day; '"Date must not be null"];
    if[day>=.z.d; '"Choose a completed UTC day"];

    dateName:`$string day;
    stageName:`$string[day],"$";
    entries:key .history.root;

    if[not dateName in entries;
        '"Partition has not been published"];
    if[stageName in entries;
        '"Staging directory still exists; inspect before completion"];

    manifest:.archive.checkReady[dateName;day];
    receipt:`day`logCount`logPath`rows#manifest;

    .history.refreshHdb[day];

    connection:hopen .cfg.endpoint[`rdb];

    result:@[connection;(`.rdb.completeDay;receipt);
        {[h;error]
            @[hclose;h;{::}];
            'error
            }[connection;]];

    hclose connection;
    result
    };

/ Verify the published snapshot, then refresh the running HDB
.history.refreshHdb:{[day]
    if[not -14h=type day;
        '"Expected a date atom"];
    if[null day;
        '"Date must not be null"];
    if[day>=.z.d;
        '"Choose a completed UTC day"];

    dateName:`$string day;
    stageName:`$string[day],"$";
    entries:key .history.root;

    if[not dateName in entries;
        '"Partition has not been published"];
    if[stageName in entries;
        '"Staging directory still exists; inspect before refresh"];

    manifest:.archive.checkReady[dateName;day];

    connection:hopen .cfg.endpoint[`hdb];

    result:@[connection;(`.hdb.refreshDay;day;manifest`rows);
        {[h;error]
            @[hclose;h;{::}];
            'error
            }[connection;]];

    hclose connection;
    result
    };