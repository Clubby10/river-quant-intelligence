"""Load the same runtime settings for Python, q launchers and Vite."""

import json
import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, fields
from ipaddress import IPv4Address
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Network:
    host: str
    tp_port: int
    rdb_port: int
    hdb_port: int
    rollover_port: int
    api_port: int
    frontend_port: int

    @property
    def api_url(self) -> str:
        return f"http://{self.host}:{self.api_port}"

    @property
    def frontend_url(self) -> str:
        return f"http://{self.host}:{self.frontend_port}"


@dataclass(frozen=True)
class Paths:
    data_dir: Path
    prediction_log: Path


@dataclass(frozen=True)
class Pipeline:
    startup_timeout_seconds: int
    q_poll_seconds: float
    http_poll_seconds: float
    rollover_ms: int


@dataclass(frozen=True)
class Exchange:
    url: str
    symbol: str


@dataclass(frozen=True)
class Ingestion:
    retry_seconds: float
    max_retry_seconds: float
    open_timeout_seconds: float
    close_timeout_seconds: float
    connect_timeout_seconds: float
    query_timeout_seconds: float
    poll_seconds: float
    log_max_bytes: int


@dataclass(frozen=True)
class Inference:
    model: Path
    poll_seconds: float
    max_lag_seconds: float


@dataclass(frozen=True)
class Api:
    feed_max_age_seconds: int
    prediction_max_age_seconds: int
    market_interval_seconds: float
    health_interval_seconds: float


@dataclass(frozen=True)
class Frontend:
    history_seconds: int
    refresh_ms: int
    retry_ms: int
    max_retry_ms: int


@dataclass(frozen=True)
class Settings:
    network: Network
    paths: Paths
    pipeline: Pipeline
    exchange: Exchange
    ingestion: Ingestion
    inference: Inference
    api: Api
    frontend: Frontend


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"{path}: {error}") from error
    if not isinstance(data, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return data


def _value(key: str, kind: type, value, environ: Mapping[str, str]):
    name = "RQI_" + key.upper().replace(".", "_")
    if name in environ:
        try:
            value = (str if kind is Path else kind)(environ[name])
        except ValueError as error:
            raise ValueError(f"Invalid {name}, expected {kind.__name__}") from error

    if kind in (str, Path):
        if not isinstance(value, str) or not value.strip() or "\x00" in value:
            raise ValueError(f"{key} must be a nonempty string")
        return Path(value).expanduser() if kind is Path else value

    if type(value) is int or (kind is float and type(value) is float):
        if value > 0 and math.isfinite(value):
            return kind(value)
    raise ValueError(f"{key} must be a positive finite {kind.__name__}")


def load_settings(local: Path = ROOT / "config/local.json",
                  environ: Mapping[str, str] | None = None) -> Settings:
    """Merge individual keys so a partial override preserves sibling defaults."""
    defaults = _read(ROOT / "config/defaults.json")
    overrides = _read(local) if local.exists() else {}
    env = os.environ if environ is None else environ
    sections = {}
    for section in fields(Settings):
        name = section.name
        base = defaults.pop(name, {})
        extra = overrides.pop(name, {})
        if not isinstance(base, dict) or not isinstance(extra, dict):
            raise ValueError(f"{name} must be a JSON object")
        values = {**base, **extra}
        parsed = {}
        for field in fields(section.type):
            key = f"{name}.{field.name}"
            parsed[field.name] = _value(key, field.type, values.pop(field.name, None), env)
        if values:
            raise ValueError(f"Unknown {name} settings: {sorted(values)}")
        if name == "paths":
            parsed["data_dir"] = (ROOT / parsed["data_dir"]).resolve()
            parsed["prediction_log"] = parsed["data_dir"] / parsed["prediction_log"]
        if name == "inference":
            parsed["model"] = ROOT / parsed["model"]
        sections[name] = section.type(**parsed)
    if defaults or overrides:
        raise ValueError(f"Unknown settings sections: {sorted(defaults | overrides)}")

    settings = Settings(**sections)
    _validate(settings)
    return settings


def _validate(settings: Settings) -> None:
    network = settings.network
    if network.host != "localhost" and not IPv4Address(network.host).is_loopback:
        raise ValueError("network.host must be localhost or a loopback IPv4 address")
    ports = {}
    for key, port in vars(network).items():
        if key.endswith("_port"):
            if port > 65535:
                raise ValueError(f"network.{key} must be between 1 and 65535")
            if port in ports:
                raise ValueError(f"Port {port} is shared by {ports[port]} and {key}")
            ports[port] = key

    url = urlsplit(settings.exchange.url)
    if url.scheme not in {"ws", "wss"} or not url.hostname:
        raise ValueError("exchange.url must be a WebSocket URL")
    if settings.exchange.symbol != "BTC/USD":
        raise ValueError("Only BTC/USD is supported by the validators and dashboard")
    if settings.ingestion.retry_seconds > settings.ingestion.max_retry_seconds:
        raise ValueError("ingestion.retry_seconds exceeds max_retry_seconds")
    if settings.frontend.retry_ms > settings.frontend.max_retry_ms:
        raise ValueError("frontend.retry_ms exceeds max_retry_ms")
    if settings.frontend.history_seconds > 3600:
        raise ValueError("frontend.history_seconds exceeds the API limit of 3600")
