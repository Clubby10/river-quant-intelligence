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