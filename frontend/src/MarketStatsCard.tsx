interface MarketStatsCardProps {
    spread: number;
    momentum: number;
    volatility: number;
}

function MarketStatsCard({ spread, momentum, volatility }: MarketStatsCardProps) {
    return (
        <div className="metric-card stats-card">
            <h2>Market Statistics</h2>

            <div className="stat-row">
                <span>Spread</span>
                <span>{spread.toFixed(3)}%</span>
            </div>

            <div className="stat-row">
                <span>Momentum</span>

                <span className={momentum > 0 ? "positive" : momentum < 0 ? "negative" : ""}>
                    {momentum > 0 ? "+" : ""}
                    {momentum.toFixed(2)}%
                </span>
            </div>

            <div className="stat-row">
                <span>Volatility</span>
                <span>{volatility.toFixed(3)}%</span>
            </div>
        </div>
    );
}

export default MarketStatsCard;