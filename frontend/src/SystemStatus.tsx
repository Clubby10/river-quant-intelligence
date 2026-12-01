interface SystemStatusProps {
    marketFeed: boolean;
    database: boolean;
    predictionEngine: boolean;
    backendApi: boolean;
}

function SystemStatus({ marketFeed, database, predictionEngine, backendApi }: SystemStatusProps) {
    const services = [
        { name: "Market Feed", online: marketFeed },
        { name: "Database", online: database },
        { name: "Prediction Engine", online: predictionEngine },
        { name: "Backend API", online: backendApi }
    ];

    return (
        <div className="system-status">
            {services.map(service => (
                <div className="status-row" key={service.name}>
                    <span
                        className={`status-dot ${
                            service.online ? "online" : "offline"
                        }`}
                        title={service.online ? "Online" : "Offline"}
                    />

                    <span>{service.name}</span>
                </div>
            ))}
        </div>
    );
}

export default SystemStatus;