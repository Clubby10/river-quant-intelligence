/** Define the market data contracts shared by the dashboard components */

export interface MarketPrice {
    symbol: string;
    price: number;
    change_10m_pct: number | null;
    timestamp: string;
}

export interface MarketStats {
    symbol: string;
    spread_bps: number;
    momentum_60s_bps: number | null;
    volatility_60s_bps: number | null;
    timestamp: string;
}

export type ConnectionStatus =
    | "connecting"
    | "connected"
    | "disconnected"
    | "error";

export interface StreamErrorMessage {
    type: "error";

    source:
        | "market_price"
        | "market_stats"
        | "prediction"
        | "health";

    detail: string;
}

export interface MarketPriceMessage {
    type: "market_price";
    data: MarketPrice
}

export type ComponentStatus = "healthy" | "unhealthy" | "unknown";

export interface SystemHealth {
    market_feed: ComponentStatus;
    database: ComponentStatus;
    prediction_engine: ComponentStatus;
    backend_api: ComponentStatus;
}

export interface MarketStatsMessage {
    type: "market_stats";
    data: MarketStats;
}

export interface HealthMessage {
    type: "health";
    data: SystemHealth;
}

export type MarketStreamMessage =
    | MarketPriceMessage
    | MarketStatsMessage
    | HealthMessage
    | StreamErrorMessage;

export function isMarketPriceMessage(value: unknown): value is MarketPriceMessage {
    if (typeof value !== "object" || value === null || !("type" in value) || value.type !== "market_price" || !("data" in value)) {
        return false;
    }

    const data = value.data;

    if (typeof data !== "object" || data === null) {
        return false;
    }

    return (
        "symbol" in data &&
        data.symbol === "BTC/USD" &&
        "price" in data &&
        typeof data.price === "number" &&
        Number.isFinite(data.price) &&
        data.price > 0 &&
        "change_10m_pct" in data &&
        (
            data.change_10m_pct === null ||
            (
                typeof data.change_10m_pct === "number" &&
                Number.isFinite(data.change_10m_pct)
            )
        ) &&
        "timestamp" in data &&
        typeof data.timestamp === "string" &&
        Number.isFinite(Date.parse(data.timestamp))
    );
}

function isRecord(value: unknown): value is Record<string, unknown> {
    return (typeof value === "object" &&
            value !== null &&
            !Array.isArray(value));
}

function isFiniteNumber(value: unknown): value is number {
    return (typeof value === "number" && Number.isFinite(value));
}

function isComponentStatus(value: unknown): value is ComponentStatus {
    return(value === "healthy" || value === "unhealthy" || value === "unknown");
}

function isMarketStatsMessage(value: unknown): value is MarketStatsMessage {
    if (!isRecord(value) || value.type !== "market_stats" || !isRecord(value.data)) {
        return false;
    }

    const data = value.data;

    return (
        data.symbol === "BTC/USD" &&
        isFiniteNumber(data.spread_bps) &&
        data.spread_bps >= 0 &&
        (
            data.momentum_60s_bps === null ||
            isFiniteNumber(data.momentum_60s_bps)
        ) &&
        (
            data.volatility_60s_bps === null ||
            (
                isFiniteNumber(data.volatility_60s_bps) &&
                data.volatility_60s_bps >= 0
            )
        ) &&
        typeof data.timestamp === "string" &&
        Number.isFinite(Date.parse(data.timestamp))
    );
}

function isHealthMessage(value: unknown): value is HealthMessage {
    if (!isRecord(value) || value.type !== "health" || !isRecord(value.data)) {
        return false;
    }

    const data = value.data;

    return (
        isComponentStatus(data.market_feed) &&
        isComponentStatus(data.database) &&
        isComponentStatus(data.prediction_engine) &&
        isComponentStatus(data.backend_api)
    );
}

function isStreamErrorMessage(value: unknown): value is StreamErrorMessage {
    return (isRecord(value) && value.type === "error" &&
        (
            value.source === "market_price" ||
            value.source === "market_stats" ||
            value.source === "prediction" ||
            value.source === "health"
        ) &&
        typeof value.detail === "string"
    );
}

export function isMarketStreamMessage(value: unknown): value is MarketStreamMessage {
    return (
        isMarketPriceMessage(value) ||
        isMarketStatsMessage(value) ||
        isHealthMessage(value) ||
        isStreamErrorMessage(value)
    );
}