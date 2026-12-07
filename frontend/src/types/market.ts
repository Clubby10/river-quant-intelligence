/** Define the market data contracts shared by the dashboard components */

export interface MarketPrice {
    symbol: string;
    price: number;
    change_10m_pct: number | null;
    timestamp: string;
}

export type ConnectionStatus =
    | "connecting"
    | "connected"
    | "disconnected"
    | "error";

export interface MarketPriceMessage {
    type: "market_price";
    data: MarketPrice
}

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