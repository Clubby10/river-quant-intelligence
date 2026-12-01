interface PredictionCardProps {
    up: number;
    neutral: number;
    down: number;
}

function PredictionCard({ up, neutral, down }: PredictionCardProps) {
    return (
        <div className="metric-card prediction-card">
            <h2>Prediction</h2>
            <span className="prediction-subtitle">
                Next 10 seconds
            </span>

            <div className="prediction-row">
                <div className="prediction-label">
                    <span>Up</span>
                    <span>{up}%</span>
                </div>

                <div className="prediction-track">
                    <div
                        className="prediction-bar up"
                        style={{ width: `${up}%` }}
                    />
                </div>
            </div>

            <div className="prediction-row">
                <div className="prediction-label">
                    <span>Neutral</span>
                    <span>{neutral}%</span>
                </div>

                <div className="prediction-track">
                    <div
                        className="prediction-bar neutral"
                        style={{ width: `${neutral}%` }}
                    />
                </div>
            </div>

            <div className="prediction-row">
                <div className="prediction-label">
                    <span>Down</span>
                    <span>{down}%</span>
                </div>

                <div className="prediction-track">
                    <div
                        className="prediction-bar down"
                        style={{ width: `${down}%` }}
                    />
                </div>
            </div>
        </div>
    );
}

export default PredictionCard;