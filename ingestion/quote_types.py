"""Convert saved quote observations into typed q rows"""

from uuid import UUID

import pykx as kx

from .quote_validation import validate_quote
from .trade_types import to_q_timestamp

def to_q_quote_row(record: dict) -> kx.List:
    validate_quote(record)

    return kx.List([
        to_q_timestamp(record["exchange_timestamp"]),
        to_q_timestamp(record["received_timestamp"]),
        kx.SymbolAtom(record["symbol"]),
        kx.FloatAtom(float(record["bid"])),
        kx.FloatAtom(float(record["bid_quantity"])),
        kx.FloatAtom(float(record["ask"])),
        kx.FloatAtom(float(record["ask_quantity"])),
        kx.GUIDAtom(UUID(record["quote_id"])),
        kx.BooleanAtom(record["is_snapshot"]),
    ])