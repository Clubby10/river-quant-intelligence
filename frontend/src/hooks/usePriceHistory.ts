/** Manage rolling Bitcoint price history from REST and WebSocket data */

import { useEffect, useRef, useState } from "react";
import { isMarketHistoryResponse } from "../types/market";
import type { ChartPoint, MarketPrice } from "../types/market";

const HISTORY_SECONDS = __DASHBOARD__.history_seconds;
const HISTORY_REFRESH_MS = __DASHBOARD__.refresh_ms;

function toSecond(timestamp: number): number {
    return Math.floor(timestamp / 1000) * 1000;
}

function buildChartPoints(prices: Map<number, number>, endTime: number): ChartPoint[] {
    const startTime = endTime - HISTORY_SECONDS * 1000;
    const points: ChartPoint[] = [];

    for (const [timestamp, price] of prices) {
        if (timestamp < startTime) {
            prices.delete(timestamp);
            continue;
        }

        if (timestamp < endTime) {
            points.push ({timestamp, price,});
        }
    }

    return points.sort((a, b) => a.timestamp - b.timestamp);
}

export function usePriceHistory(price: MarketPrice | null) {
    const prices = useRef(new Map<number, number>());
    const confirmed = useRef(new Set<number>());
    const latestTradeTime = useRef(0);
    const [points, setPoints] = useState<ChartPoint[]>([]);
    const [loading, setLoading] = useState(true);
    const [error, setError] = useState<string | null>(null);
    const [windowEnd, setWindowEnd] = useState(() => toSecond(Date.now()));

    useEffect(() => {
        const controller = new AbortController();
        let refreshID: number | undefined;

        async function loadHistory() {
            try {
                const response = await fetch(`/api/market/history?seconds=${HISTORY_SECONDS}`,
                    {
                        signal: controller.signal,
                    }
                );

                if (!response.ok) {
                    throw new Error(`History request failed: ${response.status}`);
                }

                const data: unknown = await response.json();
                if (!isMarketHistoryResponse(data)) {
                    throw new Error("Invalid market history response");
                }
                if(controller.signal.aborted) {
                    return;
                }

                for (const point of data.points) {
                    const timestamp = toSecond(Date.parse(point.timestamp));
                    prices.current.set(timestamp, point.price);
                    confirmed.current.add(timestamp);
                }

                const endTime = toSecond(Date.now());
                setPoints(buildChartPoints(prices.current, endTime));
                setWindowEnd(endTime);
                setError(null);
            } catch (error) {
                if (!controller.signal.aborted) {
                    console.error("Failed to load market history", error);
                    setError("Historical prices unavailable");
                }
            } finally {
                if (!controller.signal.aborted) {
                    setLoading(false);
                    refreshID = window.setTimeout(loadHistory, HISTORY_REFRESH_MS);
                }
            }
        }

        void loadHistory();

        return () => {
            controller.abort();
            window.clearTimeout(refreshID);
        };
    }, []);

    useEffect(() => {
        if (price === null) {
            return;
        }

        const tradeTime = Date.parse(price.timestamp);
        if (tradeTime <= latestTradeTime.current) {
            return;
        }

        latestTradeTime.current = tradeTime;
        const timestamp = toSecond(tradeTime);
        if (confirmed.current.has(timestamp)) {
            return;
        }
        prices.current.set(timestamp, price.price);
    }, [price]);

    useEffect(() => {
        function refreshChart() {
            const endTime = toSecond(Date.now());
            const startTime = endTime - HISTORY_SECONDS * 1000;

            for (const timestamp of confirmed.current) {
                if (timestamp < startTime) {
                    confirmed.current.delete(timestamp);
                }
            }

            const updatedPoints = buildChartPoints(prices.current, endTime);
            setPoints(updatedPoints);
            setWindowEnd(endTime);
        }

        const intervalId = window.setInterval(refreshChart, 1000);

        return () => {
            window.clearInterval(intervalId);
        };
    }, []);
    
    return { points, loading, error, windowStart: windowEnd - HISTORY_SECONDS * 1000, windowEnd, };
}
