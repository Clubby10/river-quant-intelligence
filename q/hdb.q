/ Resolve this before loading changes the working dir
.hdb.root:hsym `$ (system "cd"),"/data/hdb";

/ Load or reload the historical database
.hdb.load:{[]
    .Q.l `$1_string .hdb.root;
    count trades
    };

/ Reload published partitions and check the requested day's row count
.hdb.refreshDay:{[day;expectedRows]
    if[not -14h=type day;
        '"Expected a date atom"];
    if[null day;
        '"Date must not be null"];
    if[day>=.z.d;
        '"Choose a completed UTC day"];

    if[not -7h=type expectedRows;
        '"Expected a long row count"];
    if[(null expectedRows)|expectedRows<0;
        '"Invalid expected row count"];

    dateName:`$string day;
    stageName:`$string[day],"$";
    entries:key .hdb.root;

    if[not dateName in entries;
        '"Partition has not been published"];
    if[stageName in entries;
        '"Staging directory still exists; inspect before refresh"];

    .hdb.load[];

    if[not day in .Q.PV;
        '"Published day was not loaded"];

    actual:count select from trades where date=day;

    if[actual<>expectedRows;
        '"HDB row count does not match published snapshot"];

    `state`day`rows!(`refreshed;day;actual)
    };

/ An empty installation waits for its first published partition
if[`sym in key .hdb.root;
    @[.hdb.load;::;{[error]
        -2 "HDB startup failed: ",error;
        exit 1
        }]];