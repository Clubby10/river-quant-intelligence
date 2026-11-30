\l q/late.q

/ Shared location of published historical partitions
.archive.root:hsym `$ (system "cd"),"/data/hdb";

/ Verify persisted data before using a published or staged partition
.archive.checkReady:{[partitionName;day]
    partitionPath:.Q.dd[.archive.root;partitionName];
    manifest:get .Q.dd[.Q.dd[partitionPath;`trades];`$".rollover"];

    if[not 1j~manifest`version;
        '"Unsupported rollover manifest version"];
    if[not day~manifest`day;
        '"Manifest date does not match partition"];

    files:`.d`eventTime`receiveTime`sym`price`size`tradeId;
    if[not files~key manifest`checksums;
        '"Unexpected manifest file list"];

    tablePath:.Q.dd[partitionPath;`trades];
    paths:.Q.dd[tablePath;] each files;
    checksums:files!{md5 "c"$read1 x} each paths;

    if[not checksums~manifest`checksums;
        '"Partition checksum mismatch"];

    symbols:get .Q.dd[.archive.root;`sym];
    if[not (manifest`symbols)~(count manifest`symbols)#symbols;
        '"Historical symbol enumeration has changed"];

    sym::symbols;
    saved:get .Q.dd[tablePath;`];

    if[not (manifest`rows)~count saved;
        '"Partition row count mismatch"];

    manifest
    };