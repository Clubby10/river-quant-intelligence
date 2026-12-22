\l q/history.q
\l q/retention.q
\l q/quote_rollover.q

.rollover.done:`date$();
.rollover.lateDone:`symbol$();
.rollover.lastError:"";

/ Make one RDB request and close the connection on success or error
.rollover.rdb:{[request]
    connection:hopen .cfg.endpoint[`rdb];

    result:@[connection;request;
        {[h;error]
            @[hclose;h;{::}];
            'error
            }[connection;]];

    hclose connection;
    result
    };

/ Publication and completion are both safe to retry
.rollover.finish:{[day]
    .history.publishDay[day];
    .history.completeDay[day];

    .rollover.done:distinct .rollover.done,day;

    -1 "Completed rollover for ",string day;
    ::
    };

/ Verify HDB visibility, then clean up the corresponding live identities
.rollover.finishLate:{[name]
    connection:hopen .cfg.endpoint[`hdb];

    @[connection;(`.hdb.checkLate;name);
        {[h;error]
            @[hclose;h;{::}];
            'error
            }[connection;]];

    hclose connection;

    .rollover.rdb[(`.rdb.completeLate;name)];

    .rollover.lateDone:distinct .rollover.lateDone,name;

    -1 "Completed late batch ",string name;
    ::
    };

/ Resume an existing batch or archive late rows for a published date
.rollover.lateStep:{[liveDays;publishedDays]
    pending:.late.files[] except .rollover.lateDone;

    if[count pending;
        .rollover.finishLate[first pending];
        :1b];

    eligible:asc liveDays inter publishedDays;
    eligible:eligible where eligible<.z.d;

    if[0=count eligible; :0b];

    day:first eligible;
    .archive.checkReady[`$string day;day];

    rows:.rollover.rdb[
        ({[d]select from trades where (`date$eventTime)=d};day)];

    if[0=count rows; :0b];

    name:.late.publish[day;rows];
    .rollover.finishLate[name];

    1b
    };

/ Advance one rollover using the current RDB and filesystem state
.rollover.step:{[]
    state:.rollover.rdb[
        "`boundary`days!(.rdb.boundary;distinct `date$trades`eventTime)"];

    boundary:state`boundary;
    entries:key .history.root;

    published:"D"$string each entries;
    published:published where not null published;

    if[`idle=boundary`state;
        .rollover.lateStep[state`days;published]];
        
    stageNames:entries where entries like "????.??.??$";
    staged:{"D"$-1_string x} each stageNames;
    staged:staged where not null staged;

    candidates:asc distinct
        published,staged,
        ((state`days) except published),
        enlist .z.d-1;

    candidates:(candidates where candidates<.z.d)
        except .rollover.done;

    if[`idle=boundary`state;
        if[0=count candidates; : ::];
        day:first candidates];

    if[not `idle=boundary`state;
        day:boundary`day];

    dateName:`$string day;
    stageName:`$string[day],"$";

    if[dateName in entries;
        .rollover.finish[day];
        : ::];

    if[stageName in entries;
        tablePath:.Q.dd[
            .Q.dd[.history.root;stageName];
            `trades];

        if[(`$".rollover") in key tablePath;
            .rollover.finish[day];
            : ::];

        quarantine:`$string[day],".incomplete.",string[.z.p],"$";
        .history.renamePartition[stageName;quarantine]];

    if[`idle=boundary`state;
        .rollover.rdb[(`.rdb.beginDay;day)];
        : ::];

    if[`pending=boundary`state;
        : ::];

    if[not `ready=boundary`state;
        '"RDB boundary requires recovery"];

    .history.stageDay[day];
    .rollover.finish[day];

    ::
    };

/ Retry failures while avoiding repeated identical error messages
.rollover.tick:{[]
    @[{[]
        .rollover.step[];
        .rollover.lastError:"";
        };
      ::;
      {[error]
        if[not error~.rollover.lastError;
            -2 "Rollover retry pending: ",error];
        .rollover.lastError:error;
        }];
    
    .quoteRoll.tick[];
    .retention.tick[];

    ::
    };

.z.ts:{.rollover.tick[]};

system "t ",string "j"$.cfg.runtime`rolloverMs;

.rollover.tick[];