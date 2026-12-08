import { useState } from "react";
import {
    CartesianGrid,
    Line,
    LineChart,
    ReferenceLine,
    ResponsiveContainer,
    Tooltip,
    XAxis,
    YAxis,
} from "recharts";

import { usePriceHistory } from "./hooks/usePriceHistory";

import { forecastSeconds } from "./types/market";
import type { MarketPrice, Prediction, PredictionDirection } from "./types/market";

interface PriceChartProps {
    price: MarketPrice | null;
    prediction: Prediction | null;
}

const directionColors: Record<PredictionDirection, string> = {
    Up: "#22c55e",
    Neutral: "#94a3b8",
    Down: "#ef4444",
};

const chartTimeFormatter = new Intl.DateTimeFormat("en-GB", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: false,
    timeZone: "UTC",
});

const chartPriceFormatter = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
});

function PriceChart({ price, prediction }: PriceChartProps) {
    const { points, loading, error, windowStart, windowEnd,} = usePriceHistory(price);

    const predictionColor = prediction
        ? directionColors[prediction.direction]
        : "#94a3b8";

    const [history, setHistory] = useState(() => new Map<number, PredictionDirection>());
    const [chartWidth, setChartWidth] = useState(0);
    const activeTime = prediction ? Date.parse(prediction.prediction_time) : null;

    const hasExpired = [...history.keys()].some(time => time < windowStart);
    const hasUpdate = prediction && activeTime !== null && activeTime >= windowStart
        && history.get(activeTime) !== prediction.direction;
    if (hasExpired || hasUpdate) {
        const next = new Map([...history].filter(([time]) => time >= windowStart));
        if (hasUpdate) next.set(activeTime, prediction.direction);
        setHistory(next);
    }

    // Reserve room for the price axis and chart margins. Prefer the newest
    // forecast when adjacent lines would be less than four pixels apart.
    const plotWidth = Math.max(1, chartWidth - 105);
    const minGap = 4 * (windowEnd - windowStart) / plotWidth;
    const markers = [];
    let newestVisible = Infinity;
    for (const [time, direction] of [...history].sort(([a], [b]) => b - a)) {
        if (time < windowStart || time > windowEnd || newestVisible - time < minGap) continue;
        markers.push(
            <ReferenceLine
                key={time}
                x={time}
                stroke={directionColors[direction]}
                strokeDasharray="5 5"
                strokeWidth={time === activeTime ? 2 : 1}
                strokeOpacity={time === activeTime ? 1 : 0.45}
                pointerEvents="none"
            />,
        );
        newestVisible = time;
    }

    return (
        <div className="chart-card">
            <div className="chart-header">
                <h2>BTC / USD</h2>
                <span style={{ color: predictionColor }}>
                    {prediction ? `${forecastSeconds(prediction)}s forecast · ${prediction.direction}` : "Awaiting forecast"}
                </span>
            </div>

            <div className="chart-container">
                {points.length === 0 ? (
                    <p>{loading ? "Loading market history..." : error ?? "Waiting for market data..."}</p>
                ) : (
                    <ResponsiveContainer width="100%" height="100%" onResize={setChartWidth}>
                        <LineChart data={points}>
                            <CartesianGrid stroke="#244570" strokeDasharray="3 3" />
                            <XAxis
                                dataKey="timestamp"
                                type="number"
                                scale="time"
                                domain={[windowStart, windowEnd]}
                                tickFormatter={timestamp => chartTimeFormatter.format(timestamp)}
                                stroke="#94a3b8"
                                minTickGap={40}
                                allowDataOverflow
                            />
                            <YAxis
                                domain={["auto", "auto"]}
                                stroke="#94a3b8"
                                width={95}
                                tickFormatter={value => chartPriceFormatter.format(value)}
                            />
                            <Tooltip
                                isAnimationActive={false}
                                labelFormatter={time => chartTimeFormatter.format(Number(time)) + " UTC"}
                                formatter={value => [chartPriceFormatter.format(Number(value)), "BTC/USD"]}
                                contentStyle={{
                                    backgroundColor: "#0f172a",
                                    border: "1px solid #244570",
                                    borderRadius: "8px",
                                }}
                                labelStyle={{ color: "#94a3b8" }}
                            />
                            {markers}
                            <Line
                                type="linear"
                                dataKey="price"
                                name="BTC/USD"
                                stroke="#60a5fa"
                                strokeWidth={2}
                                dot={points.length === 1}
                                isAnimationActive={false}
                            />
                        </LineChart>
                    </ResponsiveContainer>
                )}
            </div>
            {error && points.length > 0 && <small>{error}</small>}
        </div>
    );
}

export default PriceChart;
