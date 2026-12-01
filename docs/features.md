# Quote and trade features

Start the feature q session from the project root so `q/features.q` can load
`q/coverage.q` and resolve `data/gaps`. The existing ingestion services need no
restart. Reload the feature module after updating it:

```q
\l q/features.q
rdb:hopen `:localhost:5001;
windowEnd:0D00:00:01 xbar .z.p;
windowStart:windowEnd-0D00:01:00;
marketFeatures:.features.rdbMarketFeatures[rdb;`$"BTC/USD";windowStart;windowEnd;0D00:00:05];
show -10#select predictionTime,volume60s,tradeIntensity60s,vwap60s,featuresReady from marketFeatures;
```

Reuse an existing `rdb` handle instead of opening another. Close it with
`hclose rdb` when finished.

## Time and units

- Output boundaries are whole-second UTC timestamps in `[startTime,endTime)`.
- Quotes use the latest collector receive time at or before each boundary.
- Trade buckets at `t` contain receive times in `[t-1s,t)`. Rolling trade
  features contain trades received in `[t-60s,t)`.
- `volume60s` is recorded BTC quantity; `tradeCount60s` counts executions;
  `tradeIntensity60s` is average recorded trades per second.
- `vwap60s` is total USD notional divided by total BTC quantity. It remains
  null when covered volume is zero. No forward filling of VWAP is performed.
- Momentum and the standard deviation of one-second returns use basis points.
  Volatility is not annualized. Their 60-second interval needs 61 sampled prices.
- The combined reader captures quotes and trades in one RDB request and
  retrieves warm-up rows before trimming to the requested output interval.

## Collection coverage

`data/gaps/quote_gaps.jsonl` and `data/gaps/exchange_gaps.jsonl` describe collector
lifecycle events. Coverage begins at a matching `subscription_restored` event.
It ends conservatively at `last_message_at`, rather than the later disconnect
detection timestamp. An open gap remains uncovered until restoration. If a
restart has no last-message evidence, the preceding connected span is discarded.
History before the first restoration is unknown.

Missing, unreadable, empty, or partially appended logs produce no confirmed
coverage. Malformed complete records, unmatched transitions, and reversed event
timestamps raise errors. Log files are read without modifying them.

Each required window must fit within one uninterrupted covered interval. This
detects gaps between grid timestamps, too. Quote coverage begins with the actual
quote selected for the oldest required price, which may predate that grid point.
Quote windows include their final timestamp; trade windows exclude it.

| Column | Meaning |
| --- | --- |
| `quoteFresh` | Selected quote meets the configured age limit |
| `tradeWindowFull` | 60 one-second trade buckets exist; does not establish collection coverage |
| `quoteCoverage` | Required quote interval fits within logged coverage |
| `tradeCoverage` | Required trade interval fits within logged coverage |
| `priceHistoryReady` | 61 fresh prices and quote coverage, in the combined result |
| `tradeHistoryReady` | Full trade window and trade coverage |
| `featuresReady` | Both price and trade history checks pass |

Uncovered rolling measurements are null, not zero. Per-second observations and
flags remain available for inspection. `featuresReady` does not imply VWAP is
non-null: a covered window with no trades has zero volume and undefined VWAP.
Model construction must explicitly choose how to handle that case.

The older quote-only functions remain diagnostic helpers; they do not apply
collection coverage. Use `rdbMarketFeatures` for the combined coverage checks.

## Limits before dataset construction

These are **logged collection coverage** checks, not proof of complete delivery.
The current logs cannot detect an unlogged process crash or all silent feed
losses, rejected messages, clock errors, or database writer backlog. Later gap
events may invalidate an earlier result; regenerate frozen datasets from the
completed logs. Collector receive time is not an RDB availability timestamp.

This reader uses only currently retained RDB data. It does not retrieve archived
trades or quotes from the HDB, so it is intended for recent observations while
the pipeline is operating normally. Historical export, source completeness,
rejection/backlog checks, and immutable dataset manifests remain necessary
before chronological model evaluation. No labels or classifiers are added here.

## Verification

```sh
.venv/bin/python -m pytest tests/test_features.py -q
```

Tests run isolated q processes and require `q` on PATH with a working license.
They do not contact the exchange or running database services. The combined
entry point is exercised using an in-process stand-in for the IPC handle that
executes the actual RDB query against isolated quote and trade tables.
