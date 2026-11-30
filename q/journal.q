/ Append one trade update instruction to an open binary hournal
.rqi.appendTrade:{[handle;row]
    handle enlist(`.rqi.insertTrade;row);
    ::
    };

/ Append a quote update instruction to the existing binary journal
.rqi.appendQuote:{[handle;row]
    handle enlist(`.rqi.insertQuote;row);
    ::
    };