\l q/features.q

/ Look ahead 10 seconds
.dataset.horizon:0D00:00:10;

.dataset.featureColumns:
    `spreadBps`bookImbalance`momentum60sBps`volatility60sBps`volume60s`tradeIntensity60s;

.dataset.label:{[rows;thresholdBps]
    if[not -9h=type thresholdBps;
        '"Expected a float threshold"];

    if[(null thresholdBps)|(thresholdBps<0f)|thresholdBps=0w;
        '"Threshold must be finite and nonnegative"];

    if[count[rows]<>count distinct select sym,predictionTime from rows;
        '"Duplicate prediction times"];

    future:select
        sym,
        predictionTime:predictionTime-.dataset.horizon,
        futureMid:mid,
        futureReady:quoteFresh&quoteCoverage
        from rows;

    work:rows lj `sym`predictionTime xkey future;

    work:update
        labelEnd:predictionTime+.dataset.horizon,
        labelReady:featuresReady&
            (0b^futureReady)&
            (not null futureMid)
        from work;

    work:update
        forwardReturnBps:?[labelReady;
            10000f*((futureMid%mid)-1f);
            0n]
        from work;

    update label:?[labelReady;
        ?[forwardReturnBps>thresholdBps;
            `up;
            ?[forwardReturnBps<neg thresholdBps;
                `down;
                `unchanged]];
        `]
        from work
    };

.dataset.split:{[rows;validationStart;testStart;testEnd]
    boundaries:(validationStart;testStart;testEnd);

    if[not all -12h=type each boundaries;
        '"Expected timestamp boundaries"];

    if[any null boundaries;
        '"Boundaries must not be null"];

    if[not (validationStart<testStart)&testStart<testEnd;
        '"Split boundaries must increase"];

    usable:select from rows where labelReady;

    train:select from usable
        where predictionTime<validationStart,
            labelEnd<validationStart;

    validation:select from usable
        where predictionTime>=validationStart,
            predictionTime<testStart,
            labelEnd<testStart;

    test:select from usable
        where predictionTime>=testStart,
            predictionTime<testEnd,
            labelEnd<testEnd;

    keep:`sym`predictionTime`labelEnd,
        .dataset.featureColumns,
        `forwardReturnBps`label;

    train:keep xcols keep#train;
    validation:keep xcols keep#validation;
    test:keep xcols keep#test;

    if[any 0=count each (train;validation;test);
        '"A split is empty; inspect coverage and time boundaries"];

    `train`validation`test!(train;validation;test)
    };

.dataset.fromRdb:{[connection;symbol;bounds;maxQuoteAge;thresholdBps]
    if[not 12h=type bounds;
        '"Expected four timestamp boundaries"];

    if[4<>count bounds;
        '"Expected start, validation start, test start, end"];

    if[any null bounds;
        '"Boundaries must not be null"];

    if[not all 0D00:00:00<1_deltas bounds;
        '"Boundaries must increase"];

    if[not bounds~0D00:00:01 xbar bounds;
        '"Use whole-second boundaries"];

    if[last[bounds]>.z.p;
        '"Dataset end must be in the past"];

    rows:.features.rdbMarketFeatures[
        connection;
        symbol;
        first bounds;
        last bounds;
        maxQuoteAge];

    labeled:.dataset.label[rows;thresholdBps];

    splits:.dataset.split[
        labeled;
        bounds 1;
        bounds 2;
        bounds 3];

    metadata:
        `version`createdAt`source`symbol`bounds`horizon`thresholdBps`maxQuoteAge`featureColumns!
        (1j;
         .z.p;
         `rdb;
         symbol;
         bounds;
         .dataset.horizon;
         thresholdBps;
         maxQuoteAge;
         .dataset.featureColumns);

    `metadata`splits!(metadata;splits)
    };