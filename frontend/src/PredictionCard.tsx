import { forecastSeconds } from "./types/market";
import type { Prediction } from "./types/market";

interface PredictionCardProps {
    prediction: Prediction | null;
}

const categories = [
    { label: "Up", key: "up" },
    { label: "Neutral", key: "neutral" },
    { label: "Down", key: "down" },
] as const;

function PredictionCard({ prediction }: PredictionCardProps) {
    return (
        <div className="metric-card prediction-card">
            <h2>Prediction</h2>

            <span className="prediction-subtitle">
                {prediction
                    ? `${forecastSeconds(prediction)}s forecast · ${prediction.direction}`
                    : "Awaiting prediction"}
            </span>

            {categories.map(({ label, key }) => {
                const percentage = prediction
                    ? prediction.probabilities[key] * 100
                    : null;

                return (
                    <div className="prediction-row" key={key}>
                        <div className="prediction-label">
                            <span>{label}</span>

                            <span>
                                {percentage === null
                                    ? "—"
                                    : `${percentage.toFixed(1)}%`}
                            </span>
                        </div>

                        <div className="prediction-track">
                            <div
                                className={`prediction-bar ${key}`}
                                style={{
                                    width: `${percentage ?? 0}%`,
                                }}
                            />
                        </div>
                    </div>
                );
            })}
        </div>
    );
}

export default PredictionCard;