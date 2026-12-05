\l q/features.q

/ List event dates with published trade or quote partitions.
.historical.catalog:{[connection]
    connection ({[unused]
        tradeDays:"D"$string each key .hdb.root;
        tradeDays:asc distinct tradeDays where not null tradeDays;

        quoteDays:.quoteArchive.days[];

        days:asc distinct tradeDays,quoteDays;

        ([]
            eventDate:days;
            tradesPublished:days in tradeDays;
            quotesPublished:days in quoteDays
            )
        };::)
    };

/ Read both feeds for one symbol and one completed event date.
.historical.readDay:{[connection;symbol;day]
    if[not -11h=type symbol;
        '"Expected a symbol atom"];

    if[null symbol;
        '"Symbol must not be empty"];

    if[not -14h=type day;
        '"Expected a date atom"];

    if[null day;
        '"Date must not be null"];

    if[day>=.z.d;
        '"Choose a completed UTC event date"];

    connection ({[s;d]
        tradeRows:.hdb.tradesForDay[d];
        quoteRows:.hdb.quotesForDay[d];

        tradeRows:select from tradeRows where sym=s;
        quoteRows:select from quoteRows where sym=s;

        `eventDate`symbol`trades`quotes!(
            d;
            s;
            `receiveTime xasc tradeRows;
            `receiveTime xasc quoteRows
            )
        };symbol;day)
    };

/ Summarize the receive-time range in each returned table.
.historical.summary:{[packet]
    tradeRows:packet`trades;
    quoteRows:packet`quotes;

    `trades`quotes!(
        select
            rows:count i,
            firstReceived:min receiveTime,
            lastReceived:max receiveTime
            from tradeRows;

        select
            rows:count i,
            firstReceived:min receiveTime,
            lastReceived:max receiveTime
            from quoteRows
        )
    };

/ Remove exact duplicate rows and reject conflicting identities.
.historical.mergeRows:{[rows;identityColumns]
    rows:distinct rows;

    identities:identityColumns#rows;

    if[count[identities]<>count distinct identities;
        '"Conflicting archived identities"];

    `receiveTime xasc rows
    };

/ Read one feed across its published event-date partitions.
.historical.readFeedWindow:{
    [connection;feed;symbol;days;startTime;endTime]

    if[not feed in `trades`quotes;
        '"Unknown archive feed"];

    if[0=count days;
        '"No published partitions for requested feed"];

    blocks:();
    j:0;

    do[count days;
        block:connection ({[f;s;d;a;b]
            rows:$[f=`trades;
                .hdb.tradesForDay[d];
                .hdb.quotesForDay[d]];

            select from rows
                where sym=s,
                    receiveTime>=a,
                    receiveTime<b
            };feed;symbol;days j;startTime;endTime);

        blocks,:enlist block;
        j+:1];

    identityColumns:$[feed=`trades;
        `sym`tradeId;
        `sym`quoteId];

    .historical.mergeRows[raze blocks;identityColumns]
    };

/ Retrieve available archived observations in [startTime;endTime).
.historical.readWindow:{[connection;symbol;startTime;endTime]
    if[not -11h=type symbol;
        '"Expected a symbol atom"];

    if[null symbol;
        '"Symbol must not be empty"];

    if[not all -12h=type each (startTime;endTime);
        '"Expected timestamp boundaries"];

    if[any null (startTime;endTime);
        '"Boundaries must not be null"];

    if[endTime<=startTime;
        '"End must be after start"];

    if[endTime>`timestamp$.z.d;
        '"Choose completed UTC receive dates"];

    catalog:.historical.catalog[connection];

    tradeDays:exec eventDate from catalog where tradesPublished;
    quoteDays:exec eventDate from catalog where quotesPublished;

    tradeRows:.historical.readFeedWindow[
        connection;
        `trades;
        symbol;
        tradeDays;
        startTime;
        endTime];

    quoteRows:.historical.readFeedWindow[
        connection;
        `quotes;
        symbol;
        quoteDays;
        startTime;
        endTime];

    `symbol`startTime`endTime`catalog`trades`quotes!(
        symbol;
        startTime;
        endTime;
        catalog;
        tradeRows;
        quoteRows
        )
    };

/ Read expanded archive history and return features with source context.
.historical.featurePacket:{[connection;symbol;startTime;endTime;maxQuoteAge]
    .features.checkMarketWindow[
        symbol;startTime;endTime;maxQuoteAge];

    historyStart:startTime-0D00:01:00;

    readStart:historyStart-(maxQuoteAge|0D00:00:01);

    packet:.historical.readWindow[
        connection;
        symbol;
        readStart;
        endTime];

    firstDay:`date$readStart;
    lastDay:`date$endTime-0D00:00:00.000000001;

    requiredDays:firstDay+til 1+lastDay-firstDay;

    catalog:packet`catalog;

    published:exec eventDate from catalog
        where tradesPublished,quotesPublished;

    if[not all requiredDays in published;
        '"Expanded window includes a date without both published feeds"];

    features:.features.marketFromRows[
        packet;
        symbol;
        startTime;
        endTime;
        maxQuoteAge];

    `features`catalog`readStart`readEnd!(
        features;
        catalog;
        readStart;
        endTime
        )
    };