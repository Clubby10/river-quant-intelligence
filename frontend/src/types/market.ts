/** Define the market data contracts shared by the dashboard components */

export interface MarketPrice {
    symbol: string;
    price: number;
    change_10m_pct: number | null;
    timestamp: string;
}

export interface MarketHistoryPoint {
    timestamp: string;
    price: number;
}

export interface MarketHistoryResponse {
    symbol: string;
    seconds: number;
    points: MarketHistoryPoint[];
}

export interface ChartPoint {
    timestamp: number;
    price: number;
}

export interface MarketStats {
    symbol: string;
    spread_bps: number;
    momentum_60s_bps: number | null;
    volatility_60s_bps: number | null;
    timestamp: string;
}

export type PredictionDirection = 
    | "Up"
    | "Neutral"
    | "Down";

export interface PredictionProbabilities {
    up: number;
    neutral: number;
    down: number;
}

export interface Prediction {
    symbol: string;
    direction: PredictionDirection;
    probabilities: PredictionProbabilities;
    prediction_time: string;
    horizon_end: string;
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

export interface PredictionMessage {
    type: "prediction";
    data: Prediction;
}

export type MarketStreamMessage =
    | MarketPriceMessage
    | MarketStatsMessage
    | PredictionMessage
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

function isProbability(value: unknown): value is number {
    return (isFiniteNumber(value) && value >= 0 && value <= 1);
}

function isPredictionProbabilities(value: unknown): value is PredictionProbabilities {
    if (!isRecord(value)) {
        return false;
    }

    if(!isProbability(value.up) || !isProbability(value.neutral) || !isProbability(value.down)) {
        return false;
    }

    const total = value.up + value.neutral + value.down;
    return Math.abs(total - 1) < 0.000001;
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

function isPredictionMessage(value: unknown): value is PredictionMessage {
    if (!isRecord(value) || value.type !== "prediction" || !isRecord(value.data)) {
        return false;
    }

    const data = value.data;

    return (
        data.symbol === "BTC/USD" &&
        (
            data.direction === "Up" ||
            data.direction === "Neutral" ||
            data.direction === "Down"
        ) &&
        isPredictionProbabilities(data.probabilities) &&
        typeof data.prediction_time === "string" &&
        typeof data.horizon_end === "string" &&
        Number.isFinite(Date.parse(data.prediction_time)) &&
        Number.isFinite(Date.parse(data.horizon_end)) &&
        Date.parse(data.horizon_end) >
            Date.parse(data.prediction_time)
    );
}

function isMarketHistoryPoint(value: unknown): value is MarketHistoryPoint {
    return (
        isRecord(value) &&
        typeof value.timestamp === "string" &&
        Number.isFinite(Date.parse(value.timestamp)) &&
        isFiniteNumber(value.price) &&
        value.price > 0
    );
}

export function isMarketHistoryResponse(value: unknown): value is MarketHistoryResponse {
    return (
        isRecord(value) &&
        value.symbol === "BTC/USD" &&
        isFiniteNumber(value.seconds) &&
        Number.isInteger(value.seconds) &&
        value.seconds >= 1 &&
        value.seconds <= 3600 &&
        Array.isArray(value.points) &&
        value.points.every(isMarketHistoryPoint)
    );
}

export function isMarketStreamMessage(value: unknown): value is MarketStreamMessage {
    return (
        isMarketPriceMessage(value) ||
        isMarketStatsMessage(value) ||
        isPredictionMessage(value) ||
        isHealthMessage(value) ||
        isStreamErrorMessage(value)
    );
}

export function forecastSeconds(prediction: Prediction): number {
    return (Date.parse(prediction.horizon_end) - Date.parse(prediction.prediction_time)) / 1000;
}
