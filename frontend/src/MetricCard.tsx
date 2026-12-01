interface MetricCardProps {
    title: string;
    value: string;
    accent?: boolean;
}

function MetricCard({ title, value, accent = false }: MetricCardProps) {
    return (
        <div className="metric-card">
            <h2>{title}</h2>
            <p className={accent ? "accent" : ""}>{value}</p>
        </div>
    );
}

export default MetricCard;