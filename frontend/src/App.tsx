import type { MouseEvent } from "react";
import { useMarketStream } from "./hooks/useMarketStream";
import MetricCard from "./MetricCard";
import PredictionCard from "./PredictionCard";
import PriceChart from "./PriceChart";
import MarketStatsCard from "./MarketStatsCard";
import SystemStatus from "./SystemStatus";
import "./App.css";

const priceFormatter = new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
});

function App() {

    const { price, connectionStatus } = useMarketStream();

    const formattedPrice = price 
        ? priceFormatter.format(price.price)
        : connectionStatus === "connecting" ? "Loading..." : "-";

    function handleMouseMove(event: MouseEvent<HTMLDivElement>) {
        const x = event.clientX;
        const y = event.clientY;

        event.currentTarget.style.setProperty("--mouse-x", `${x}px`);
        event.currentTarget.style.setProperty("--mouse-y", `${y}px`);
    }

    return (
        <div
            className="dashboard"
            onMouseMove={handleMouseMove}
        >
            <header className="dashboard-header">
                <div className="header-left">
                    <div className="brand">RIVER / QUANT</div>
                    <h1>River Quant Intelligence</h1>
                    <p>Market Overview</p>
                </div>

                <SystemStatus
                    marketFeed={true}
                    database={true}
                    predictionEngine={false}
                    backendApi={true}
                />
            </header>

            <div className="metrics">
                <MetricCard title="Bitcoin" value={formattedPrice} change={price?.change_10m_pct ?? null} />
                <MarketStatsCard spread={0.025} momentum={0.14} volatility={0.082}/>
                <PredictionCard up={64} neutral={25} down={10}/>
            </div>

            <PriceChart direction="up" />
        </div>
    );
}

export default App;