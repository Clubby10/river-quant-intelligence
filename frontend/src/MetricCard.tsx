interface MetricCardProps {
    title: string;
    value: string;
}

function MetricCard({ title, value}: MetricCardProps) {
    return (
        <div className="metric-card">
            <h2>{title}</h2>
            <p>{value}</p>
        </div>
    );
}

export default MetricCard;