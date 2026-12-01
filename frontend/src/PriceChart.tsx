import {
    LineChart,
    Line,
    XAxis,
    YAxis,
    CartesianGrid,
    Tooltip,
    ResponsiveContainer,
    ReferenceLine,
    Legend
} from "recharts";

interface PricePoint {
    time: string;
    price: number | null;
    prediction: number | null;
}

interface PriceChartProps {
    direction: "up" | "neutral" | "down";
}

/* Temp data */
const data: PricePoint[] = [
    { time: "12:00:00", price: 92320, prediction: null },
    { time: "12:00:10", price: 92380, prediction: null },
    { time: "12:00:20", price: 92360, prediction: null },
    { time: "12:00:30", price: 92420, prediction: null },
    { time: "12:00:40", price: 92400, prediction: null },
    { time: "12:00:50", price: 92480, prediction: null },
    { time: "12:01:00", price: 92450, prediction: 92450 },
    { time: "12:01:10", price: null, prediction: 92490 }
];

function PriceChart({ direction }: PriceChartProps) {
    const colors = {
        up: "#22c55e",
        neutral: "94a3b8",
        down: "ef444"
    };

    const predictionColor = colors[direction];

    return (
        <div className="chart-card">
            <div className="chart-header">
                <h2>BTC / USD</h2>
                <span>10-second forecast</span>
            </div>

            <div className="chart-container">
                <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={data}>
                        <CartesianGrid stroke="#244570" strokeDasharray="3 3" />

                        <XAxis dataKey="time" stroke="#94a3b8" />

                        <YAxis domain={["auto", "auto"]} stroke="#94a3b8" />

                        <Tooltip />

                        <Legend />

                        <ReferenceLine x="12:01:00" stroke="#94a3b8" strokeDasharray="4 4" />

                        <Line type="linear" dataKey="price" name="Actual Price" stroke="#60a5fa" strokeWidth={2} dot={false} />

                        <Line type="linear" dataKey="prediction" name="Predicted Price" stroke={predictionColor} strokeWidth={2} strokeDasharray="6 5" dot={false} />
                    </LineChart>
                </ResponsiveContainer>
            </div>
        </div>
    );
}

export default PriceChart;