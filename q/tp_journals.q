.tp.logRoot:hsym `$ (system "cd"),"/data/tp";
.tp.manifestPath:.Q.dd[.tp.logRoot;`journals];
.tp.utcDate:{.z.d};

/ The final row is active; older rows have fixed message counts
.tp.checkJournals:{[plan]
    if[not 98h=type plan;
        '"Expected a journal manifest table"];
    if[not `day`logName`logCount~cols plan;
        '"Unexpected journal manifest columns"];
    if[0=count plan;
        '"Journal manifest must not be empty"];
    if[not 14 11 7h~type each value flip plan;
        '"Invalid journal manifest types"];

    days:plan`day;
    if[any null days;
        '"Journal dates must not be null"];
    if[not days~asc distinct days;
        '"Journal dates must be strictly increasing"];

    names:{`$"trades.",string[x],".log"} each days;
    if[`trades.log=first plan`logName;
        names[0]:`trades.log];
    if[not names~plan`logName;
        '"Unexpected journal filenames"];

    if[not null last plan`logCount;
        '"Active journal count must be null"];

    closed:-1_plan`logCount;
    if[any null closed;
        '"Closed journal counts must not be null"];
    if[any (closed<0)|closed=0Wj;
        '"Invalid closed journal count"];

    plan
    };

.tp.countJournal:{[path]
    n:-11!(-2;path);

    if[not -7h=type n;
        '"Journal has an invalid tail; recovery required"];

    n
    };

/ Publish the manifest by replacing one file in the same directory
.tp.saveJournals:{[plan]
    .tp.checkJournals[plan];

    temporary:.Q.dd[.tp.logRoot;`journals.tmp];
    temporary set plan;

    if[not plan~get temporary;
        '"Journal manifest verification failed"];

    previous:system "cd";
    system "cd ",1_string .tp.logRoot;

    @[system;"r journals.tmp journals";
        {[directory;error]
            system "cd ",directory;
            'error
            }[previous;]];

    system "cd ",previous;
    ::
    };

/ Adopt the original journal once, or restore an existing manifest
.tp.openJournal:{[]
    entries:key .tp.logRoot;
    fresh:not `journals in entries;

    if[fresh;
        if[count (entries where entries like "trades*.log")
            except enlist `trades.log;
            '"Manifest missing beside rotated journals; recovery required"];

        legacy:.Q.dd[.tp.logRoot;`trades.log];
        if[not `trades.log in entries;
            legacy set ()];

        .tp.journals:([]day:enlist .tp.utcDate[];
            logName:enlist `trades.log;
            logCount:enlist 0Nj)];

    if[not fresh;
        .tp.journals:get .tp.manifestPath];

    .tp.checkJournals[.tp.journals];

        .tp.loadRetired[];

    paths:.Q.dd[.tp.logRoot;] each .tp.journals`logName;
    counts:.tp.journals`logCount;

    needed:where not
        (.tp.journals`logName) in .tp.retired`logName;

    counts[needed]:.tp.countJournal each paths needed;

    if[not (-1_counts)~-1_.tp.journals`logCount;
        '"Closed journal counts do not match the manifest"];

    extras:(entries where entries like "trades*.log")
        except .tp.journals`logName;

    if[any 0<.tp.countJournal each .Q.dd[.tp.logRoot;] each extras;
        '"Unlisted journal contains events; recovery required"];

    / A rebuilt tickerplant must never reuse raw offsets from another journal set.
    streamFile:.Q.dd[.tp.logRoot;`streamId];
    if[fresh | not `streamId in entries;
        streamFile set `long$.z.p];
    .tp.streamId:get streamFile;

    if[fresh;
        .tp.saveJournals[.tp.journals]];

    .tp.logPath:last paths;
    .tp.logCount:last counts;
    .tp.logHandle:hopen .tp.logPath;
    .tp.purgeRetired[];

    ::
    };

/ Switch journals before the first trade of a new UTC day
.tp.ensureJournalDay:{[]
    day:.tp.utcDate[];
    activeDay:last .tp.journals`day;

    if[day=activeDay; : ::];

    if[day<activeDay;
        '"UTC date moved behind the active journal"];

    name:`$"trades.",string[day],".log";
    path:.Q.dd[.tp.logRoot;name];

    if[not name in key .tp.logRoot;
        path set ()];

    if[0<>.tp.countJournal[path];
        '"Next journal already contains events"];

    updated:.tp.journals;
    updated[count[updated]-1;`logCount]:.tp.logCount;
    updated,:enlist `day`logName`logCount!(day;name;0Nj);

    handle:hopen path;
    .tp.saveJournals[updated];

    hclose .tp.logHandle;

    .tp.journals:updated;
    .tp.logPath:path;
    .tp.logCount:0j;
    .tp.logHandle:handle;

    ::
    };

.tp.replayPlan:{[]
    plan:([]logCount:(-1_.tp.journals`logCount),.tp.logCount;
        logPath:.Q.dd[.tp.logRoot;] each .tp.journals`logName);

    keep:not (.tp.journals`logName) in .tp.retired`logName;

    plan where keep
    };