\l q/quote_archive.q

.quoteRoll.done:`date$();
.quoteRoll.lateDone:`symbol$();
.quoteRoll.lastDay:0Nd;
.quoteRoll.lastError:"";

.quoteRoll.hdb:{[request]
    connection:hopen .cfg.endpoint[`hdb];

    result:@[connection;request;
        {[h;error]
            @[hclose;h;{::}];
            'error
            }[connection;]];

    hclose connection;
    result
    };

.quoteRoll.finishDay:{[day]
    .quoteArchive.publishDay[day];
    .quoteRoll.hdb[(`.hdb.checkQuoteDay;day)];
    .rollover.rdb[(`.rdb.completeQuoteDay;day)];

    .quoteRoll.done:distinct .quoteRoll.done,day;

    -1 "Completed quote rollover for ",string day;
    ::
    };

.quoteRoll.finishLate:{[name]
    .quoteRoll.hdb[(`.hdb.checkLateQuotes;name)];
    .rollover.rdb[(`.rdb.completeLateQuotes;name)];

    .quoteRoll.lateDone:distinct .quoteRoll.lateDone,name;

    -1 "Completed late quote batch ",string name;
    ::
    };

.quoteRoll.step:{[]
    published:.quoteArchive.days[];

    pending:published except .quoteRoll.done;
    if[count pending;
        .quoteRoll.finishDay[first pending];
        : ::];

    pendingLate:.quoteArchive.lateFiles[] except .quoteRoll.lateDone;
    if[count pendingLate;
        .quoteRoll.finishLate[first pendingLate];
        : ::];

    entries:key .quoteArchive.root;
    stages:entries where entries like "????.??.??$";

    if[count stages;
        stage:first asc stages;
        day:"D"$-1_string stage;
        .quoteArchive.checkDay[day];

        tablePath:.Q.dd[
            .Q.dd[.quoteArchive.root;stage];
            `quotes];

        if[(`$".rollover") in key tablePath;
            .quoteRoll.finishDay[day];
            : ::];

        quarantine:`$string[day],".incomplete.",string[.z.p],"$";
        .quoteArchive.rename[
            .quoteArchive.root;
            stage;
            quarantine];

        : ::];

    days:.rollover.rdb[
        "asc distinct exec `date$eventTime from quotes where eventTime<`timestamp$.z.d"];

    if[0=count days; : ::];

    day:first days;

    if[not null .quoteRoll.lastDay;
        later:days where days>.quoteRoll.lastDay;
        if[count later; day:first later]];

    .quoteRoll.lastDay:day;

    rows:.rollover.rdb[
        ({[d]select from quotes where (`date$eventTime)=d};day)];

    if[0=count rows; : ::];

    if[day in published;
        name:.quoteArchive.publishLate[day;rows];
        .quoteRoll.finishLate[name];
        : ::];

    .quoteArchive.stageDay[day;rows];
    .quoteRoll.finishDay[day];

    ::
    };

.quoteRoll.tick:{[]
    @[{[]
        .quoteRoll.step[];
        .quoteRoll.lastError:"";
        };
      ::;
      {[error]
        if[not error~.quoteRoll.lastError;
            -2 "Quote rollover retry pending: ",error];
        .quoteRoll.lastError:error;
        }];

    ::
    };