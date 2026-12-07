import type { MarketStats } from "./types/market";

interface MarketStatsCardProps {
    stats: MarketStats | null;
}

function formatBasisPoints(value: number | null, showSign = false): string {
    if (value === null) {
        return "—";
    }
    const percentage = value / 100;
    const sign = showSign && percentage > 0 ? "+" : "";
    return `${sign}${percentage.toFixed(4)}%`;
}

function MarketStatsCard({ stats }: MarketStatsCardProps) {
    const spread = stats?.spread_bps ?? null;
    const momentum = stats?.momentum_60s_bps ?? null;
    const volatility = stats?.volatility_60s_bps ?? null;

    const momentumClass = momentum === null || momentum === 0 ? "" : momentum > 0 ? "positive" : "negative";

    return (
        <div className="metric-card stats-card">
            <h2>Market Statistics</h2>

            <div className="stat-row">
                <span>Spread</span>
                <span>{formatBasisPoints(spread)}</span>
            </div>

            <div className="stat-row">
                <span>Momentum</span>

                <span className={momentumClass}>
                    {formatBasisPoints(momentum, true)}
                </span>
            </div>

            <div className="stat-row">
                <span>Volatility</span>
                <span>{formatBasisPoints(volatility)}</span>
            </div>
        </div>
    );
}

export default MarketStatsCard;