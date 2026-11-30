\l q/late.q
\l q/quote_archive.q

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

/ Return original and late trades for one completed event date
.hdb.tradesForDay:{[day]
    if[not -14h=type day; '"Expected a date atom"];
    if[null day; '"Date must not be null"];
    if[day>=.z.d; '"Choose a completed UTC day"];

    .hdb.load[];

    if[not day in .Q.PV;
        '"Historical date has not been published"];

    original:select eventTime,receiveTime,sym,price,size,tradeId
        from trades where date=day;

    original:update sym:value sym from original;
    combined:original,.late.rows[day];

    result:0!select
        first eventTime,
        first receiveTime,
        first price,
        first size
        by sym,tradeId
        from combined;

    result:(cols .late.empty) xcols result;

    `eventTime`tradeId xasc result
    };

/ Confirm that a published batch is visible through the historical API
.hdb.checkLate:{[name]
    rows:.late.read[name];
    day:first `date$rows`eventTime;
    visible:.hdb.tradesForDay[day];

    if[not all rows in visible;
        '"Late batch does not match historical query results"];

    count rows
    };

.hdb.quotesForDay:{[day]
    original:.quoteArchive.readDay[day];
    combined:original,.quoteArchive.lateRows[day];
    .quoteArchive.merge[combined]
    };

.hdb.checkQuoteDay:{[day]
    rows:.quoteArchive.readDay[day];
    visible:.hdb.quotesForDay[day];

    if[not all rows in visible;
        '"Quote partition is not visible through the HDB"];

    count rows
    };

.hdb.checkLateQuotes:{[name]
    rows:.quoteArchive.readLate[name];
    day:first `date$rows`eventTime;
    visible:.hdb.quotesForDay[day];

    if[not all rows in visible;
        '"Late quotes are not visible through the HDB"];

    count rows
    };

/ An empty installation waits for its first published partition
if[`sym in key .hdb.root;
    @[.hdb.load;::;{[error]
        -2 "HDB startup failed: ",error;
        exit 1
        }]];