"""Decode Kraken ticker snapshots and updates."""

import json

from collections.abc import Callable
from decimal import Decimal
from uuid import uuid4

from .exchange_messages import reject_json_constant
from .quote_validation import validate_quote
from .rejections import RejectionLog


SOURCE = "kraken:websocket-v2:ticker"


def normalize_quote(quote: object, received_at: str, message_type: str,) -> dict:
    if not isinstance(quote, dict):
        raise ValueError("Each quote must be a JSON object.")

    record = {
        "exchange": "kraken",
        "symbol": quote["symbol"],
        "quote_id": str(uuid4()),
        "exchange_timestamp": quote["timestamp"],
        "received_timestamp": received_at,
        "bid": str(quote["bid"]),
        "bid_quantity": str(quote["bid_qty"]),
        "ask": str(quote["ask"]),
        "ask_quantity": str(quote["ask_qty"]),
        "is_snapshot": message_type == "snapshot",
    }

    validate_quote(record)
    return record

def extract_quotes(raw_message: str | bytes, received_at: str, expected_symbol: str, rejections: RejectionLog, *, on_subscribed: Callable[[], None] | None = None,) -> list[dict]:
    raw = (raw_message.encode("utf-8") if isinstance(raw_message, str) else raw_message)

    try:
        message = json.loads(raw.decode("utf-8"), parse_float=Decimal, parse_constant=reject_json_constant,)

        if not isinstance(message, dict):
            raise ValueError("The exchange message must be a JSON object.")

        if message.get("method") == "subscribe":
            success = message.get("success")

            if success is False:
                raise RuntimeError(f"Quote subscription failed: {message.get('error')}")

            if success is not True:
                raise ValueError("Subscription response lacks a boolean success.")

            result = message.get("result")

            if not isinstance(result, dict) or result.get("channel") != "ticker" or result.get("symbol") != expected_symbol:
                raise ValueError("Unexpected quote subscription response.")

            if on_subscribed is not None:
                on_subscribed()

            return []

        channel = message.get("channel")

        if channel in ("heartbeat", "status"):
            return []

        if channel != "ticker":
            raise ValueError(f"Unexpected quote channel: {channel!r}")

        message_type = message.get("type")

        if message_type not in ("snapshot", "update"):
            raise ValueError(f"Invalid quote message type: {message_type!r}")

        quotes = message.get("data")

        if not isinstance(quotes, list) or not quotes:
            raise ValueError("Quote data must be a nonempty list.")

    except (UnicodeError, ValueError) as error:
        rejections.write(raw, SOURCE, str(error))
        return []

    records = []

    for index, quote in enumerate(quotes):
        try:
            record = normalize_quote(quote, received_at,message_type,)

            if record["symbol"] != expected_symbol:
                raise ValueError(f"Expected {expected_symbol}, got {record['symbol']}.")

        except (KeyError, ValueError) as error:
            rejections.write(raw, SOURCE, f"Invalid quote: {error}", item_index=index,)
            continue

        records.append(record)

    return records