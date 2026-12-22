/ Invoked by scripts/generate_dataset.py from the project root.
\l q/dataset.q

.generate.run:{[]
    source:`$getenv `RQI_DATASET_SOURCE;

    if[null source;source:`rdb];

    if[not source in `rdb`hdb;
        '"Unknown dataset source"];

    symbol:`$getenv `RQI_DATASET_SYMBOL;
    maxAge:0D00:00:01*"J"$getenv `RQI_DATASET_MAX_AGE;
    threshold:"F"$getenv `RQI_DATASET_THRESHOLD;

    explicit:getenv `RQI_DATASET_START;

    if[(source=`hdb)&0=count explicit;
        '"HDB datasets require explicit boundaries"];

    connection:hopen hsym `$.cfg.runtime[`host],":",getenv `RQI_DATASET_PORT;

    bounds:$[count explicit;
        "P"$getenv each
            `RQI_DATASET_START`RQI_DATASET_VALIDATION`RQI_DATASET_TEST`RQI_DATASET_END;
        .generate.autoBounds[connection;symbol;maxAge]];

    -1 "Source: ",string source;
    show `start`validation`test`end!bounds;

    builder:$[source=`hdb;
        .dataset.fromHdb;
        .dataset.fromRdb];

    bundle:builder[connection;symbol;bounds;maxAge;threshold];

    hclose connection;

    -1 "Rows retained after coverage and label-boundary checks:";
    show count each bundle`splits;

    -1 "Training label counts:";
    show select rows:count i by label from (bundle`splits)`train;

    -1 "Small datasets verify the pipeline; they do not establish predictive performance.";

    path:hsym `$getenv `RQI_DATASET_OUTPUT;

    path set bundle;

    if[not bundle~get path;
        '"Dataset readback mismatch"];

    ::
    };

.generate.autoBounds:{[connection;symbol;maxAge]
    / One remote request captures both feed ranges consistently.
    ranges:connection ({[s]
        qtimes:exec receiveTime from quotes where sym=s;
        ttimes:exec receiveTime from trades where sym=s;
        if[(0=count qtimes)|0=count ttimes;'"No quotes or trades for requested symbol"];
        (min qtimes;min ttimes;max qtimes;max ttimes)
        };symbol);
    step:0D00:00:01;
    / Round up beyond warm-up; use the older feed endpoint to avoid its tail.
    earliest:step+step xbar (max 2#ranges)+0D00:01:00+maxAge;
    stop:step xbar min (.z.p),2_ranges;
    duration:0D00:01:00*"J"$getenv `RQI_DATASET_MINUTES;
    start:earliest|stop-duration;
    seconds:`long$(stop-start) div step;
    if[seconds<60;'"Not enough overlapping RDB history: collect longer, then retry"];
    validation:start+step*`long$floor 0.6*seconds;
    test:start+step*`long$floor 0.8*seconds;
    (start;validation;test;stop)
    };

@[.generate.run;::;{[error]
    -2 "Dataset generation failed: ",error;
    exit 1
    }];
exit 0;
