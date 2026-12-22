"""Report nearest-rank latency percentiles from pytest-benchmark samples."""

import json
import math
import sys
from pathlib import Path


def report(name, values):
    samples = sorted(values)
    percentiles = [samples[math.ceil(p * len(samples)) - 1] for p in (0.50, 0.95, 0.99)]
    print(f"{name:55} {len(samples):5} " + " ".join(f"{p:10.4f}" for p in percentiles))


if __name__ == "__main__":
    print(
        f"{'Milliseconds per operation':55} {'n':>5} {'p50':>10} {'p95':>10} {'p99':>10}"
    )
    for case in json.loads(Path(sys.argv[1]).read_text())["benchmarks"]:
        report(case["name"], [seconds * 1000 for seconds in case["stats"]["data"]])
        if "rows" in case["extra_info"]:
            print(
                f"  Rows/second at mean latency: {case['extra_info']['rows'] / case['stats']['mean']:,.0f}"
            )
        if "event_to_client_ms" in case["extra_info"]:
            print(
                "Event age at WebSocket client (ms)",
                [round(v, 2) for v in case["extra_info"]["event_to_client_ms"]],
            )
