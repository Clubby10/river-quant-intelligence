"""Local trade and BBO streams with Kraken v2 envelopes."""

import json
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from threading import Thread

from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve


def feed(socket):
    request = json.loads(socket.recv(timeout=5))
    channel = request["params"]["channel"]
    assert channel in ("trade", "ticker")
    assert request["params"]["symbol"] == ["BTC/USD"]
    socket.send(
        json.dumps(
            {
                "method": "subscribe",
                "success": True,
                "result": {"channel": channel, "symbol": "BTC/USD"},
            }
        )
    )
    try:
        sequence = 0
        while True:
            sequence += 1
            price = 80000 + (sequence // 5) % 17
            item = {"timestamp": datetime.now(UTC).isoformat(), "symbol": "BTC/USD"}
            if channel == "trade":
                item.update(price=price, qty=1, trade_id=sequence, side="buy")
            else:
                item.update(bid=price - 1, ask=price + 1, bid_qty=1, ask_qty=2)
            socket.send(
                json.dumps({"channel": channel, "type": "update", "data": [item]})
            )
            time.sleep(0.2)
    except ConnectionClosed:
        return


@contextmanager
def fake_exchange(handler=feed):
    server = serve(handler, "127.0.0.1", 0)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"ws://127.0.0.1:{server.socket.getsockname()[1]}"
    finally:
        server.shutdown()
        thread.join(timeout=5)
