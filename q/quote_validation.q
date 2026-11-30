.rqi.quoteTypes:-12 -12 -11 -9 -9 -9 -9 -2 -1h;

/ Validate a quote before journaling or inserting it
.rqi.validateQuote:{[row]
    if[not 0h=type row;
        '"Expected a quote row list"];

    if[not .rqi.quoteTypes~type each row;
        '"Invalid quote row types"];

    if[any null each row;
        '"Quote fields must not be null"];

    if[not (`$"BTC/USD")~row 2;
        '"Unsupported quote symbol"];

    numbers:row 3 4 5 6;

    if[any numbers<=0f;
        '"Quote prices and quantities must be positive"];

    if[any numbers=0w;
        '"Quote prices and quantities must be finite"];

    if[(row 3)>row 5;
        '"Best bid cannot exceed best ask"];

    row
    };