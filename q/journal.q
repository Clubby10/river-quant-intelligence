/ Append one trade update instruction to an open binary hournal
.rqi.appendTrade:{[handle;row]
    handle enlist(`.rqi.insertTrade;row);
    ::
    };