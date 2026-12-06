\l q/quote_validation.q

.quoteArchive.root:hsym `$ (system "cd"),"/data/quote_hdb";
.quoteArchive.lateRoot:hsym `$ (system "cd"),"/data/quote_late";

.quoteArchive.empty:([]
    eventTime:`timestamp$();
    receiveTime:`timestamp$();
    sym:`symbol$();
    bid:`float$();
    bidSize:`float$();
    ask:`float$();
    askSize:`float$();
    quoteId:`guid$();
    isSnapshot:`boolean$()
    );

.quoteArchive.files:
    `.d`eventTime`receiveTime`sym`bid`bidSize`ask`askSize`quoteId`isSnapshot;

.quoteArchive.checkDay:{[day]
    if[not -14h=type day; '"Expected a date atom"];
    if[null day; '"Date must not be null"];
    if[day>=.z.d; '"Choose a completed UTC day"];
    day
    };

.quoteArchive.checkRows:{[day;rows]
    .quoteArchive.checkDay[day];

    if[not 98h=type rows; '"Expected a quote table"];
    if[not (cols .quoteArchive.empty)~cols rows;
        '"Unexpected quote columns"];
    if[not 12 12 11 9 9 9 9 2 1h~type each value flip rows;
        '"Unexpected quote column types"];

    if[not all day=`date$rows`eventTime;
        '"Quote archive contains another event date"];

    identities:select sym,quoteId from rows;
    if[count[identities]<>count distinct identities;
        '"Duplicate quote identities"];

    .rqi.validateQuote each flip value flip rows;
    rows
    };

.quoteArchive.days:{[]
    names:key .quoteArchive.root;
    days:"D"$string each names;

    names:names where not null days;
    days:days where not null days;

    if[not names~`$string each days;
        '"Unexpected quote partition name"];

    asc days
    };

.quoteArchive.lateFiles:{[]
    names:key .quoteArchive.lateRoot;
    asc names where names like "batch.*"
    };

.quoteArchive.readPartition:{[name;day]
    .quoteArchive.checkDay[day];

    partition:.Q.dd[.quoteArchive.root;name];
    tablePath:.Q.dd[partition;`quotes];
    manifest:get .Q.dd[tablePath;`$".rollover"];

    if[not 99h=type manifest;
        '"Invalid quote manifest"];
    if[not `version`day`rows`checksums`symbols~key manifest;
        '"Unexpected quote manifest fields"];
    if[not 1j~manifest`version;
        '"Unsupported quote manifest version"];
    if[not day~manifest`day;
        '"Quote manifest date mismatch"];

    files:.quoteArchive.files;
    if[not files~key manifest`checksums;
        '"Unexpected quote manifest file list"];

    paths:.Q.dd[tablePath;] each files;
    checksums:files!{md5 "c"$read1 x} each paths;

    if[not checksums~manifest`checksums;
        '"Quote partition checksum mismatch"];

    domain:get .Q.dd[.quoteArchive.root;`quoteSym];
    if[not (manifest`symbols)~(count manifest`symbols)#domain;
        '"Quote symbol enumeration has changed"];

    quoteSym::domain;

    rows:select from get .Q.dd[tablePath;`];
    rows:update sym:value sym from rows;

    if[not (manifest`rows)~count rows;
        '"Quote partition row count mismatch"];

    .quoteArchive.checkRows[day;rows]
    };

.quoteArchive.readDay:{[day]
    .quoteArchive.checkDay[day];

    if[not day in .quoteArchive.days[];
        '"Historical quote date has not been published"];

    .quoteArchive.readPartition[`$string day;day]
    };

.quoteArchive.rename:{[root;sourceName;targetName]
    previous:system "cd";
    system "cd ",1_string root;

    @[system;"r ",string[sourceName]," ",string targetName;
        {[directory;error]
            system "cd ",directory;
            'error
            }[previous;]];

    system "cd ",previous;
    ::
    };

.quoteArchive.stageDay:{[day;rows]
    .quoteArchive.checkRows[day;rows];

    name:`$string day;
    stage:`$string[day],"$";
    entries:key .quoteArchive.root;

    if[name in entries; '"Quote partition already exists"];
    if[stage in entries; '"Quote staging directory already exists"];

    rows:`sym`eventTime`quoteId xasc rows;

    tablePath:.Q.dd[
        .Q.dd[.quoteArchive.root;stage];
        `quotes];

    (.Q.dd[tablePath;`]) set
        .Q.ens[.quoteArchive.root;rows;`quoteSym];

    saved:select from get .Q.dd[tablePath;`];
    saved:update sym:value sym from saved;

    if[not rows~saved;
        '"Staged quote readback mismatch"];

    files:.quoteArchive.files;
    paths:.Q.dd[tablePath;] each files;

    manifest:`version`day`rows`checksums`symbols!
        (1j;day;count rows;
         files!{md5 "c"$read1 x} each paths;
         get .Q.dd[.quoteArchive.root;`quoteSym]);

    (.Q.dd[tablePath;`$".rollover"]) set manifest;

    .quoteArchive.readPartition[stage;day];
    manifest
    };

.quoteArchive.publishDay:{[day]
    .quoteArchive.checkDay[day];

    name:`$string day;
    stage:`$string[day],"$";
    entries:key .quoteArchive.root;

    if[(name in entries)&stage in entries;
        '"Both staged and published quote partitions exist"];

    if[name in entries;
        :count .quoteArchive.readDay[day]];

    if[not stage in entries;
        '"No staged quote partition exists"];

    rows:.quoteArchive.readPartition[stage;day];
    .quoteArchive.rename[.quoteArchive.root;stage;name];

    count rows
    };

.quoteArchive.readLate:{[name]
    packet:get .Q.dd[.quoteArchive.lateRoot;name];

    if[not 99h=type packet; '"Invalid late quote envelope"];
    if[not `version`day`checksum`data~key packet;
        '"Unexpected late quote fields"];
    if[not 1j~packet`version;
        '"Unsupported late quote version"];

    rows:.quoteArchive.checkRows[packet`day;packet`data];
    if[0=count rows; '"Late quote batch must not be empty"];

    if[not (packet`checksum)~md5 "c"$-8!rows;
        '"Late quote checksum mismatch"];

    rows
    };

.quoteArchive.publishLate:{[day;rows]
    .quoteArchive.checkRows[day;rows];
    if[0=count rows; '"Late quote batch must not be empty"];

    .quoteArchive.readDay[day];

    suffix:string .z.p;
    temporary:`$"pending.",suffix;
    published:`$"batch.",suffix;
    entries:key .quoteArchive.lateRoot;

    if[(temporary in entries)|published in entries;
        '"Late quote filename already exists"];

    packet:`version`day`checksum`data!
        (1j;day;md5 "c"$-8!rows;rows);

    (.Q.dd[.quoteArchive.lateRoot;temporary]) set packet;

    if[not rows~.quoteArchive.readLate[temporary];
        '"Late quote readback mismatch"];

    .quoteArchive.rename[
        .quoteArchive.lateRoot;
        temporary;
        published];

    published
    };

.quoteArchive.lateRows:{[day]
    result:.quoteArchive.empty;
    names:.quoteArchive.lateFiles[];
    i:0;

    do[count names;
        rows:.quoteArchive.readLate[names i];

        if[day=first `date$rows`eventTime;
            result:result,rows];

        i+:1];

    result
    };

.quoteArchive.merge:{[rows]
    rows:distinct rows;
    identities:select sym,quoteId from rows;

    if[count[identities]<>count distinct identities;
        '"Conflicting historical quote identity"];

    `eventTime`quoteId xasc rows
    };

.quoteArchive.keys:{.quoteArchive.newKeys[`date$();`symbol$()]};

.quoteArchive.newKeys:{[knownDays;knownLate]
    identities:select sym,quoteId from .quoteArchive.empty;
    published:.quoteArchive.days[];
    days:published except knownDays;
    i:0;

    do[count days;
        rows:.quoteArchive.readDay[days i];
        identities:identities,select sym,quoteId from rows;
        i+:1];

    names:.quoteArchive.lateFiles[] except knownLate;
    i:0;

    do[count names;
        rows:.quoteArchive.readLate[names i];
        day:first `date$rows`eventTime;

        if[not day in published;
            '"Late quotes have no published base partition"];

        identities:identities,select sym,quoteId from rows;
        i+:1];

    distinct identities
    };