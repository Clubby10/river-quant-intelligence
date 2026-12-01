"""Exercise q feature calculations in isolated q processes, without live services."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
Q = shutil.which("q")
pytestmark = pytest.mark.skipif(Q is None, reason="q executable is required")


def run_q(tmp_path, body, error=None):
    script = tmp_path / "case.q"
    script.write_text('\\l q/features.q\nassert:{[ok]if[not ok;\'"assertion failed"]};\n' + body + '\nexit 0;\n')
    result = subprocess.run([Q, str(script), "-q"], cwd=ROOT, capture_output=True, text=True, timeout=20)
    output = result.stdout + result.stderr
    if error:
        assert result.returncode != 0 and error in output, output
    else:
        assert result.returncode == 0, output
        assert "'" not in result.stderr, output


def event(kind, at, identity="a", last=None):
    result = dict(event=kind, exchange="kraken", symbol="BTC/USD", gap_id=identity)
    if kind == "gap_opened":
        result.update(detected_at=at, last_message_at=last, reason="test")
    else:
        result["restored_at"] = at
    return result


def stamp(seconds):
    return f"2026-11-30T12:{seconds // 60:02d}:{seconds % 60:02d}+00:00"


def qpath(path):
    return "hsym `$" + json.dumps(str(path))


def write_log(path, events):
    path.write_text("".join(json.dumps(item) + "\n" for item in events))
    return qpath(path)


GRID = '''
s:([]sym:65#`$"BTC/USD";predictionTime:2026.11.30D12:00:00+0D00:00:01*til 65);
r:([]sym:3#`$"BTC/USD";receiveTime:2026.11.30D12:00:00.100 2026.11.30D12:00:00.500 2026.11.30D12:01:00;price:100 110 120f;size:1 3 2f);
'''


def test_trade_boundaries_weighted_price_and_warmup(tmp_path):
    run_q(tmp_path, GRID + '''
a:.features.tradeFeatures[s;r];
assert[all null 59#a`volume60s];
assert[2 2 1~(a`tradeCount60s)59 60 61];
assert[4 4 2f~(a`volume60s)59 60 61];
assert[107.5 107.5 120f~(a`vwap60s)59 60 61];
assert[0.000001>abs ((a`tradeIntensity60s)60)-2%60f];
''')


def test_no_recorded_trades_keeps_zero_volume_and_null_vwap(tmp_path):
    run_q(tmp_path, GRID + '''
a:.features.tradeFeatures[s;0#r];
assert[0=last a`tradeCount60s];
assert[0f=last a`volume60s];
assert[null last a`vwap60s];
''')


def test_rolling_quote_history_recovers_only_after_full_clean_window(tmp_path):
    run_q(tmp_path, '''
r:([]sym:130#`BTC;predictionTime:2026.11.30D12:00:00+0D00:00:01*til 130;mid:100f+0.01*til 130;quoteFresh:130#1b);
r:update quoteFresh:0b from r where i=65;
a:.features.rollingQuoteFeatures[r];
assert[(a`priceHistoryReady)60];
assert[not any (a`priceHistoryReady)65+til 61];
assert[(a`priceHistoryReady)126];
assert[all null (a`volatility60sBps)65+til 61];
''')


def test_gap_parser_uses_last_message_and_leaves_open_gap_uncovered(tmp_path):
    path = write_log(tmp_path / "gaps.jsonl", [
        event("gap_opened", stamp(0)), event("subscription_restored", stamp(1)),
        event("gap_opened", stamp(20), "b", stamp(17)),
    ])
    run_q(tmp_path, f'''
a:.coverage.read[{path};`$"BTC/USD";2026.11.30D12:03:00];
assert[1=count a];
assert[2026.11.30D12:00:01=first a`startTime];
assert[2026.11.30D12:00:17=first a`endTime];
''')


@pytest.mark.parametrize("contents", [None, "", '{"event":'])
def test_missing_empty_or_partial_log_fails_closed(tmp_path, contents):
    path = tmp_path / "gaps.jsonl"
    if contents is not None:
        path.write_text(contents)
    run_q(tmp_path, f'assert[0=count .coverage.read[{qpath(path)};`$"BTC/USD";.z.p]];')


def test_restart_without_last_message_discards_uncertain_connected_span(tmp_path):
    path = write_log(tmp_path / "gaps.jsonl", [
        event("gap_opened", stamp(0)), event("subscription_restored", stamp(1)),
        event("gap_opened", stamp(20), "b"), event("subscription_restored", stamp(21), "b"),
    ])
    run_q(tmp_path, f'''
a:.coverage.read[{path};`$"BTC/USD";2026.11.30D12:00:30];
assert[1=count a];
assert[2026.11.30D12:00:21=first a`startTime];
assert[2026.11.30D12:00:30=first a`endTime];
''')


@pytest.mark.parametrize("events,message", [
    ([event("subscription_restored", stamp(1))], "Unmatched restoration"),
    ([event("gap_opened", stamp(2)), event("subscription_restored", stamp(1))], "out of order"),
    ([event("gap_opened", stamp(2), last=stamp(3))], "Last message follows"),
])
def test_invalid_gap_history_is_rejected(tmp_path, events, message):
    path = write_log(tmp_path / "gaps.jsonl", events)
    run_q(tmp_path, f'.coverage.read[{path};`$"BTC/USD";.z.p];', error=message)


def test_window_masks_respect_endpoints_and_subsecond_gaps(tmp_path):
    run_q(tmp_path, '''
c:([]startTime:2026.11.30D12:00:00 2026.11.30D12:00:10.900;endTime:2026.11.30D12:00:10.100 2026.11.30D12:05:00);
s:enlist 2026.11.30D12:00:00;
e:enlist 2026.11.30D12:00:10.100;
assert[all .coverage.windowMask[c;s;e;0b]];
assert[not any .coverage.windowMask[c;s;e;1b]];
assert[not any .coverage.windowMask[c;s;enlist 2026.11.30D12:00:11;1b]];
assert[not any .coverage.windowMask[c;enlist 2026.11.30D11:59:59;e;0b]];
''')


@pytest.mark.parametrize("gap_feed", [None, "quotes", "trades", "missing"])
def test_combined_entrypoint_coverage_and_atomic_query(tmp_path, gap_feed):
    good = [event("gap_opened", stamp(0)), event("subscription_restored", stamp(1))]
    for feed, filename in [("quotes", "quote_gaps.jsonl"), ("trades", "exchange_gaps.jsonl")]:
        events = list(good)
        if gap_feed == feed:
            events += [event("gap_opened", stamp(80), "b", stamp(79)),
                       event("subscription_restored", stamp(81), "b")]
        if gap_feed != "missing":
            write_log(tmp_path / filename, events)
    ready = "1b" if gap_feed is None else "0b"
    run_q(tmp_path, f'''
.coverage.root:{qpath(tmp_path)};
quotes:([]sym:121#`$"BTC/USD";receiveTime:2026.11.30D12:00:00+0D00:00:01*til 121;eventTime:2026.11.30D12:00:00+0D00:00:01*til 121;bid:121#99f;ask:121#101f;bidSize:121#1f;askSize:121#1f);
trades:([]sym:enlist `$"BTC/USD";receiveTime:enlist 2026.11.30D12:01:30;price:enlist 100f;size:enlist 2f);
calls:0;
mock:{{[request]calls+:1;.[first request;1_request]}};
a:.features.rdbMarketFeatures[mock;`$"BTC/USD";2026.11.30D12:02:00;2026.11.30D12:02:01;0D00:00:05];
assert[1=calls];
assert[1=count a];
assert[{ready}=first a`featuresReady];
'''+ ('''
assert[2f=first a`volume60s];
assert[100f=first a`vwap60s];
''' if gap_feed is None else '') + ('''
assert[null first a`volume60s];
assert[null first a`vwap60s];
''' if gap_feed in ("trades", "missing") else '') + ('''
assert[null first a`momentum60sBps];
''' if gap_feed in ("quotes", "missing") else ''))
