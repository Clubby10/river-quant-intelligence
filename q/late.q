.late.root:hsym `$ (system "cd"),"/data/late";

.late.empty:([]eventTime:`timestamp$();
    receiveTime:`timestamp$();
    sym:`symbol$();
    price:`float$();
    size:`float$();
    tradeId:`long$());

.late.files:{[]
    names:key .late.root;
    asc names where names like "batch.*"
    };

/ Validate a nonempty batch belonging to one completed UTC date
.late.checkRows:{[day;rows]
    if[not -14h=type day; '"Expected a date atom"];
    if[null day; '"Date must not be null"];
    if[day>=.z.d; '"Late archive requires a completed UTC day"];

    if[not 98h=type rows; '"Expected a trade table"];
    if[not (cols .late.empty)~cols rows;
        '"Unexpected late-trade columns"];
    if[not 12 12 11 9 9 7h~type each value flip rows;
        '"Unexpected late-trade column types"];
    if[0=count rows; '"Late batch must not be empty"];
    if[not all day=`date$rows`eventTime;
        '"Late batch contains another event date"];

    identities:select sym,tradeId from rows;
    if[count[identities]<>count distinct identities;
        '"Duplicate identities in late batch"];

    rows
    };

/ Read and verify a published or temporary batch
.late.read:{[name]
    packet:get .Q.dd[.late.root;name];

    if[not 99h=type packet; '"Invalid late-batch envelope"];
    if[not `version`day`checksum`data~key packet;
        '"Unexpected late-batch fields"];
    if[not 1j~packet`version;
        '"Unsupported late-batch version"];

    rows:.late.checkRows[packet`day;packet`data];

    if[not (packet`checksum)~md5 "c"$-8!rows;
        '"Late-batch checksum mismatch"];

    rows
    };

/ Publish one batch without replacing existing historical files
.late.publish:{[day;rows]
    .late.checkRows[day;rows];

    suffix:string .z.p;
    temporary:`$"pending.",suffix;
    published:`$"batch.",suffix;

    if[published in key .late.root;
        '"Late-batch filename already exists"];

    packet:`version`day`checksum`data!
        (1j;day;md5 "c"$-8!rows;rows);

    (.Q.dd[.late.root;temporary]) set packet;

    if[not rows~.late.read[temporary];
        '"Late-batch readback mismatch"];

    previous:system "cd";
    system "cd ",1_string .late.root;

    @[system;"r ",string[temporary]," ",string published;
        {[directory;error]
            system "cd ",directory;
            'error
            }[previous;]];

    system "cd ",previous;
    published
    };

/ Read one event date, or all dates when day is null
.late.rows:{[day]
    result:.late.empty;
    names:.late.files[];
    i:0;

    do[count names;
        batch:.late.read[names i];

        if[(null day)|day=first `date$batch`eventTime;
            result:result,batch];

        i+:1];

    result
    };

.late.keys:{[]
    rows:.late.rows[0Nd];
    distinct select sym,tradeId from rows
    };