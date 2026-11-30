"""Validate normalized best bid/ask observations"""

from decimal import Decimal
from uuid import UUID

from .trade_validation import SUPPORTED_SYMBOLS, validate_positive_number, validate_timestamp

REQUIRED_FIELDS = frozenset({
    "exchange",
    "symbol",
    "quote_id",
    "exchange_timestamp",
    "received_timestamp",
    "bid",
    "bid_quantity",
    "ask",
    "ask_quantity",
    "is_snapshot",
})

def validate_quote(record: object) -> None:
    if not isinstance(record, dict):
        raise ValueError("A quote record must be a JSON object.")
    
    missing = REQUIRED_FIELDS.difference(record)
    if missing:
        raise ValueError(f"Missing required fields: {', '.join(sorted(missing))}")
    
    if record["exchange"] != "kraken":
        raise ValueError("Only Kraken quotes are supported.")
    
    symbol = record["symbol"]
    if not isinstance(symbol, str) or symbol not in SUPPORTED_SYMBOLS:
        raise ValueError(f"Unsupported trading pair: {symbol!r}")
    
    quote_id = record["quote_id"]
    if not isinstance(quote_id, str):
        raise ValueError("quote_id must be a UUID string.")
    
    try:
        parsed_id = UUID(quote_id)
    except ValueError as error:
        raise ValueError("quote_id must be a valid UUID") from error
    
    if parsed_id.int == 0 or str(parsed_id) != quote_id:
        raise ValueError("quote_id must be a nonzero canonical UUID.")

    if type(record["is_snapshot"]) is not bool:
        raise ValueError("is_snapshot must be a boolean.")

    for field in ("bid", "bid_quantity", "ask", "ask_quantity"):
        validate_positive_number(record[field], field)

    bid = Decimal(str(record["bid"]))
    ask = Decimal(str(record["ask"]))

    if bid > ask:
        raise ValueError("Best bid cannot exceed best ask.")

    validate_timestamp(
        record["exchange_timestamp"],
        "exchange_timestamp",
    )
    validate_timestamp(
        record["received_timestamp"],
        "received_timestamp",
    )

    