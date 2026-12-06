\l q/quote_archive.q

.retention.quoteCoverage:
    select sym,quoteId from .quoteArchive.empty;

.retention.logRoot:hsym `$ (system "cd"),"/data/tp";
.retention.nextCheck:.z.p;
.retention.lastError:"";

.retention.tp:{[request]
    connection:hopen `:localhost:5010;

    result:@[connection;request;
        {[h;error]
            @[hclose;h;{::}];
            'error
            }[connection;]];

    hclose connection;
    result
    };

/ Build coverage from verified files, not cached RDB identities
.retention.archiveKeys:{[]
    entries:key .archive.root;
    dates:"D"$string each entries;

    names:entries where not null dates;
    days:dates where not null dates;

    identities:select sym,tradeId from .late.empty;
    i:0;

    do[count names;
        .archive.checkReady[names i;days i];

        path:.Q.dd[
            .Q.dd[.Q.dd[.archive.root;names i];`trades];
            `];

        saved:get path;
        batchKeys:select sym,tradeId from saved;
        batchKeys:update sym:value sym from batchKeys;

        identities:identities,batchKeys;

        i+:1];

    distinct identities,.late.keys[]
    };

/ Inspect journal instructions without inserting trades
.retention.inspect:{[message]
    if[not 0h=type message;
        '"Unexpected journal record"];

    if[2<>count message;
        '"Unexpected journal record length"];

    if[`.rqi.insertQuote~first message;
        row:.rqi.validateQuote[message 1];
        if[0=count select from .retention.quoteCoverage where quoteId=row 7,sym=row 2;
            .retention.covered:0b];

        : ::];

    if[not `.rqi.insertTrade~first message;
        '"Unsupported journal instruction"];

    row:message 1;

    if[not -12 -12 -11 -9 -9 -7h~type each row;
        '"Invalid journal trade types"];

    if[0=count select from .retention.coverage where tradeId=row 5,sym=row 2;
        .retention.covered:0b];

    ::
    };

/ Stream through the captured journal, restoring the previous handler
.retention.isCovered:{[path;limit]
    previous:@[value;`.z.ps;{value}];

    .retention.covered:1b;
    .z.ps:.retention.inspect;

    actual:@[{-11!x};(limit;path);
        {[handler;error]
            .z.ps:handler;
            'error
            }[previous;]];

    .z.ps:previous;

    if[actual<>limit;
        '"Incomplete journal coverage scan"];

    .retention.covered
    };

/ Retire at most one covered journal per scheduled check
.retention.run:{[]
    .retention.tp[".tp.purgeRetired[]"];

    candidates:.retention.tp[".tp.retentionCandidates[]"];

    if[0=count candidates; : ::];

    .retention.coverage:update `g#tradeId from .retention.archiveKeys[];
    .retention.quoteCoverage:update `g#quoteId from .quoteArchive.keys[];
    i:0;

    do[count candidates;
        name:(candidates`logName)i;
        limit:(candidates`logCount)i;
        path:.Q.dd[.retention.logRoot;name];

        if[.retention.isCovered[path;limit];
            retired:.retention.tp[
                (`.tp.retireJournal;name;limit)];

            if[retired;
                -1 "Retired journal ",string name];

            : ::];

        i+:1];

    ::
    };

.retention.tick:{[]
    if[.z.p<.retention.nextCheck; : ::];

    .retention.nextCheck:.z.p+0D01:00:00;

    @[{[]
        .retention.run[];
        .retention.lastError:"";
        };
      ::;
      {[error]
        if[not error~.retention.lastError;
            -2 "Retention retry pending: ",error];

        .retention.lastError:error;
        .retention.nextCheck:.z.p+0D00:01:00;
        }];

    ::
    };