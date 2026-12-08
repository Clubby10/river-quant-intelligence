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

    const predictionStart = prediction
        ? Date.parse(prediction.prediction_time)
        : null;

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
                    <ResponsiveContainer width="100%" height="100%">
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
                            {predictionStart !== null && predictionStart >= windowStart &&
                                predictionStart <= windowEnd && (
                                    <ReferenceLine
                                        x={predictionStart}
                                        stroke={predictionColor}
                                        strokeDasharray="5 5"
                                        strokeWidth={2}
                                    />
                                )}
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
