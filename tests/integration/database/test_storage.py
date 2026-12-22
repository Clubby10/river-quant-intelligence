"""Test state transitions using production q functions on a disposable database."""

import pytest

pytestmark = pytest.mark.q

ROWS = r"""
t:`timestamp$.z.d-2;
r:(t;t;`BTC;100f;2f;42j);
qr:(t;t;`$"BTC/USD";99f;1f;101f;2f;first 1?0Ng;0b);
"""


def test_schema_and_idempotent_out_of_order_updates(run_rdb):
    run_rdb(
        ROWS
        + """
if[not `eventTime`receiveTime`sym`price`size`tradeId~cols trades;exit 2];
if[not 12 12 11 9 9 9 9 2 1h~type each value flip quotes;exit 3];
do[2;.rqi.insertTrade[r];.rqi.insertQuote[qr]];
.rqi.insertTrade[(t-1;t;`BTC;102f;1f;40j)];
.rqi.insertTrade[(t;t;`ETH;1f;1f;42j)];
if[not 42 40 42~trades`tradeId;exit 4];
if[1<>count quotes;exit 5];
conflict:@[.rqi.insertQuote;@[qr;3;:;98f];{x}];
if[not "Conflicting quote identity"~conflict;exit 6];
if[not 99f=first quotes`bid;exit 7];
"""
    )


def test_wrong_rollover_receipt_preserves_snapshot_and_late_rows(run_rdb):
    run_rdb(
        ROWS
        + """
d:`date$t;
.rqi.insertTrade[r];
.rdb.boundary:`state`day`logCount`logPath!(`ready;d;1j;`:example);
.rdb.frozenTrades:trades;
.rqi.insertTrade[(t;t;`BTC;101f;1f;43j)];
receipt:`day`logCount`logPath`rows!(d;1j;`:example;1j);
err:@[.rdb.completeDay;@[receipt;`rows;:;2j];{x}];
if[not "Completion does not match active snapshot"~err;exit 2];
if[2<>count trades;exit 3];
do[2;.rdb.completeDay[receipt]];
if[not (enlist 43j)~trades`tradeId;exit 4];
if[not `idle=.rdb.boundary`state;exit 5];
if[0<>.rqi.insertTrade[r];exit 6];
"""
    )


def test_late_batch_verification_rejects_changed_bytes(run_rdb):
    run_rdb(
        ROWS
        + """
name:.late.publish[`date$t;enlist (cols trades)!r];
path:.Q.dd[.late.root;name];
packet:get path;
packet[`data]:update price:0f from packet`data;
path set packet;
if[not "Late-batch checksum mismatch"~@[.late.read;name;{x}];exit 2];
"""
    )


def test_retirement_excludes_active_recent_and_in_use_journals(run_rdb):
    run_rdb(r"""
\l q/tp_journals.q
\l q/tp_retention.q
.tp.journals:([]day:.z.d-9 7 0;logName:`old`recent`active;logCount:3 1 0N);
.tp.retired:([]logName:`symbol$();logCount:`long$());
.tp.replayUsers:enlist 1i;
if[not (enlist `old)~.tp.retentionCandidates[]`logName;exit 2];
if[.tp.retireJournal[`old;3j];exit 3];
if[count .tp.retired;exit 4];
""")


@pytest.mark.parametrize(
    "counts,reason",
    [
        ("1 2", "Active journal count must be null"),
        ("0N 0N", "Closed journal counts must not be null"),
        ("-1 0N", "Invalid closed journal count"),
    ],
)
def test_manifest_rejects_invalid_counts(run_rdb, counts, reason):
    run_rdb(
        r"""
\l q/tp_journals.q
days:.z.d-1 0;
names:{`$"trades.",string[x],".log"} each days;
plan:([]day:days;logName:names;logCount:COUNTS);
if[not "REASON"~@[.tp.checkJournals;plan;{x}];exit 2];
""".replace("COUNTS", counts).replace("REASON", reason)
    )
