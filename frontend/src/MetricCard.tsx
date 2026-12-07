interface MetricCardProps {
    title: string;
    value: string;
    change: number | null;
}

function MetricCard({ title, value, change }: MetricCardProps) {
    return (
        <div className="metric-card price-card">
            <h2>{title}</h2>

            <div className="price-content">
                <p>{value}</p>

                <div className="price-change">
                    {change === null ? (<span>-</span>) : ( 
                        <span className={change > 0 ? "positive" : change < 0 ? "negative" : "unchnaged"}>
                            {change > 0 ? "+" : ""}
                            {change.toFixed(2)}%
                        </span>
                    )}

                    <span className="change-period">
                        Past10m
                    </span>
                </div>
            </div>
        </div>
    );
}

export default MetricCard;