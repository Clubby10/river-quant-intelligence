"""Opt-in supervised stack, offline market simulator and Chromium."""

import json
import subprocess
import time
from urllib.error import HTTPError

import pytest
from websockets.sync.client import connect

from config import ROOT
from tests.helpers.fake_kraken import fake_exchange
from tests.helpers.pipeline import TestStack

pytestmark = [pytest.mark.system, pytest.mark.timeout(190)]


def test_market_and_prediction_flow(tmp_path, fitted_model):
    with fake_exchange() as exchange:
        stack = TestStack(tmp_path, fitted_model, exchange)
        with stack.running():
            with connect(
                stack.url.replace("http:", "ws:") + "/ws/market", open_timeout=5
            ) as stream:
                for _ in range(20):
                    msg = json.loads(stream.recv(timeout=5))
                    if msg["type"] == "market_price":
                        assert 80000 <= msg["data"]["price"] <= 80016
                        break
                else:
                    pytest.fail(stack.diagnostics())
            assert stack.request("/health")["database"] == "healthy"
            deadline = time.monotonic() + 85
            while True:
                try:
                    forecast = stack.request("/prediction")
                    break
                except HTTPError as error:
                    if error.code != 503 or time.monotonic() >= deadline:
                        pytest.fail(stack.diagnostics())
                    time.sleep(0.5)
            assert forecast["direction"] in ("Up", "Down", "Neutral")
            assert sum(forecast["probabilities"].values()) == pytest.approx(1)
            assert (stack.data / "custom/live.db").is_file()
            assert len(stack.request("/market/history?seconds=30")["points"]) >= 20
            assert stack.request("/market/stats")["spread_bps"] > 0
            assert all(
                value == "healthy" for value in stack.request("/health").values()
            )
    with stack.running(dashboard=False):
        import pykx as kx

        with kx.SyncQConnection(
            host="127.0.0.1", port=stack.ports["rdb"], timeout=5
        ) as connection:
            counts = connection("(count trades;count quotes;.rdb.replayed)").py()
            assert min(counts) > 100
            assert sum(counts[:2]) == counts[2]


@pytest.mark.browser
def test_browser(tmp_path, fitted_model):
    with fake_exchange() as exchange:
        stack = TestStack(tmp_path, fitted_model, exchange)
        with stack.running():
            subprocess.run(
                [
                    "node_modules/.bin/playwright",
                    "test",
                    "tests/e2e",
                    "--workers=1",
                    "--output",
                    str(tmp_path / "browser"),
                ],
                cwd=ROOT / "frontend",
                check=True,
                timeout=135,
                env={**stack.env, "RQI_TEST_DASHBOARD": stack.url},
            )


def test_collector_reconnects_after_interrupted_subscriptions(tmp_path, fitted_model):
    from threading import Lock

    from tests.helpers.fake_kraken import feed

    attempts = []
    lock = Lock()

    def disconnect_first_two(socket):
        with lock:
            attempts.append(1)
            disconnect = len(attempts) <= 2
        if disconnect:
            socket.recv(timeout=5)
            socket.close(code=1012, reason="fixture restart")
        else:
            feed(socket)

    with fake_exchange(disconnect_first_two) as exchange:
        stack = TestStack(tmp_path, fitted_model, exchange)
        with stack.running():
            deadline = time.monotonic() + 15
            while stack.request("/health")["market_feed"] != "healthy":
                if time.monotonic() > deadline:
                    pytest.fail(stack.diagnostics())
                time.sleep(0.2)
            assert len(attempts) >= 4
            for name in ["quote_gaps.jsonl", "exchange_gaps.jsonl"]:
                events = (stack.data / "gaps" / name).read_text().splitlines()
                assert json.loads(events[-1])["event"] == "subscription_restored"
