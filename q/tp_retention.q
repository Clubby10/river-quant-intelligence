.tp.retiredPath:.Q.dd[.tp.logRoot;`retired];

/ Retirement records must match closed journals in the manifest
.tp.checkRetired:{[records]
    if[not 98h=type records;
        '"Expected a retirement table"];
    if[not `logName`logCount~cols records;
        '"Unexpected retirement columns"];
    if[not 11 7h~type each value flip records;
        '"Unexpected retirement column types"];
    if[count[records]<>count distinct records`logName;
        '"Duplicate retirement records"];

    closed:select logName,logCount from .tp.journals;
    closed:-1_closed;

    if[not all records in closed;
        '"Retirement records do not match closed journals"];

    records
    };

.tp.loadRetired:{[]
    .tp.retired:([]logName:`symbol$();logCount:`long$());

    if[`retired in key .tp.logRoot;
        .tp.retired:get .tp.retiredPath];

    .tp.checkRetired[.tp.retired];
    ::
    };

/ Persist retirement before deleting any journal
.tp.saveRetired:{[records]
    .tp.checkRetired[records];

    temporary:.Q.dd[.tp.logRoot;`retired.tmp];
    temporary set records;

    if[not records~get temporary;
        '"Retirement record verification failed"];

    previous:system "cd";
    system "cd ",1_string .tp.logRoot;

    @[system;"r retired.tmp retired";
        {[directory;error]
            system "cd ",directory;
            'error
            }[previous;]];

    system "cd ",previous;
    ::
    };

/ Retry deletion of files already recorded as retired
.tp.purgeRetired:{[]
    names:(.tp.retired`logName) inter key .tp.logRoot;
    hdel each .Q.dd[.tp.logRoot;] each names;
    ::
    };

/ Return closed, unretired journals older than seven UTC days
.tp.retentionCandidates:{[]
    closed:-1_.tp.journals;

    select logName,logCount from closed
        where day<.z.d-7,
              not logName in .tp.retired`logName
    };

/ Called by the coordinator after checking archive coverage
.tp.retireJournal:{[name;expectedCount]
    candidate:select from .tp.retentionCandidates[]
        where logName=name,logCount=expectedCount;

    if[name in .tp.retired`logName;
        .tp.purgeRetired[];
        :1b];

    if[1<>count candidate;
        '"Journal is not eligible for retirement"];

    if[count .tp.replayUsers;
        :0b];

    records:.tp.retired,
        enlist `logName`logCount!(name;expectedCount);

    @[.tp.saveRetired;records;{[error]
        -2 "Retirement commit failed: ",error;
        exit 1
        }];

    .tp.retired:records;
    .tp.purgeRetired[];

    1b
    };