import type { ComponentStatus, SystemHealth } from "./types/market";

interface SystemStatusProps {
    health: SystemHealth | null;
}

const statusClasses: Record<ComponentStatus, string> = {
    healthy: "online",
    unhealthy: "offline",
    unknown: "unknown",
};

const services = [
    { name: "Market Feed", key: "market_feed" },
    { name: "Database", key: "database" },
    { name: "Prediction Engine", key: "prediction_engine" },
    { name: "Backend API", key: "backend_api" },
] as const;

function SystemStatus({ health }: SystemStatusProps) {
    return (
        <div className="system-status">
            {services.map(({ name, key }) => {
                const status = health?.[key] ?? "unknown";

                return (
                    <div className="status-row" key={key}>
                        <span
                            className={`status-dot ${statusClasses[status]}`}
                            title={status}
                            role="img"
                            aria-label={`${name}: ${status}`}
                        />
                        <span>{name}</span>
                    </div>
                );
            })}
        </div>
    );
}

export default SystemStatus;
