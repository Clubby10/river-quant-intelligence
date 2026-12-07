# River Quant Intelligence

Watch BTC/USD move on Kraken and see how a classifier expects the mid-price to change over the next 10 seconds. River collects trades and quotes, computes market features in kdb+/q, and streams prices, predictions, and service health to a React dashboard through FastAPI.

![River Quant dashboard with a five-minute Bitcoin chart, market statistics, forecast probabilities, and service health](assets/images/dashboard.png)

*The dashboard is running with simulated prices, predictions, and health indicators. The dotted line extends the chart to the end of the forecast window.*

## Dashboard demo

![River Quant dashboard updating over 57 seconds](assets/video/dashboard.webp)

[Watch with sound and playback controls (MP4, 7 MB)](assets/video/river-quant-dashboard-demo.mp4)

## Read the forecast

![Bitcoin price and ten-minute change alongside spread, momentum, volatility, and three forecast probabilities](assets/images/metrics.png)

*In this simulated example, Up has the highest probability at 54%. That number describes one forecast. It does not measure historical accuracy.*

The Bitcoin card shows the ten-minute price change. The middle card shows the bid–ask spread alongside 60-second momentum and volatility. The prediction card shows how the model divides probability among three outcomes.

With the default threshold of one basis point (0.01%), a mid-price move above +0.01% is **Up**, a move below −0.01% is **Down**, and anything in between, including both boundaries, is **Neutral**. The horizon is 10 seconds. River logs predictions in SQLite and places no orders.

## API usage

Query the backend directly while the dashboard is running.

```sh
curl 'http://127.0.0.1:8000/market/history?seconds=300'
curl 'http://127.0.0.1:8000/prediction'
```

| Route | Returns |
| --- | --- |
| `GET /market/price` | Latest BTC/USD price and ten-minute change |
| `GET /market/history` | Completed seconds of price history, from 1 to 3,600 seconds, default 60 |
| `GET /market/stats` | Spread, momentum, and volatility in basis points |
| `GET /prediction` | Direction, class probabilities, prediction time, and horizon end |
| `GET /health` | Market feed, database, prediction engine, and API status |
| `WS /ws/market` | Live market, prediction, health, and error messages |

## Architecture

Follow a Kraken event from the top down. The live path scores the latest feature row every second. The training path uses recorded events to build labeled examples and produces the model that live inference loads.

```mermaid
flowchart TB
    subgraph ingest["1 · Market data ingestion"]
        K["Kraken BTC/USD WebSocket"]
        K --> T["Trade collector"]
        K --> Q["Quote collector"]
        T & Q --> RAW[("Rotating JSONL captures")]
        RAW --> W["Trade and quote writers"]
    end

    subgraph store["2 · kdb+/q storage and recovery"]
        TP["Tickerplant · 5010"] -->|Live updates| RDB[("Real-time database · 5001")]
        TP --> J[("Recovery journals")]
        J -.->|Replay on restart| RDB
        RDB -->|Completed UTC days and late events| RO["Rollover · 5013"]
        RO -->|Publish partitions| HDB[("Historical database · 5012")]
    end
    W -->|q IPC| TP

    subgraph train["3 · Dataset generation and training"]
        DATA["q features and 10-second labels"] --> SPLIT["Chronological splits"]
        SPLIT --> EVAL["Walk-forward model comparison"]
        SPLIT --> FIT["Fit scikit-learn pipeline"]
        FIT --> MODEL[("Versioned joblib model")]
    end
    RDB -->|Recent rows| DATA
    HDB -->|Archived rows| DATA

    subgraph live["4 · Live inference"]
        F["Latest q feature row"] -->|Ready and on time| P["Predict Up, Neutral or Down"]
        P --> LOG[("SQLite prediction log")]
    end
    RDB -->|PyKX| F
    MODEL -.->|Load at startup| P

    subgraph web["5 · FastAPI and React"]
        API["FastAPI · 8000"] -->|REST| HIST["Price history"]
        API -->|WebSocket| STREAM["Price, stats, forecast and health"]
        HIST --> UI["React dashboard · 5173"]
        STREAM --> UI
    end
    RDB -->|Live market data| API
    HDB -->|Historical prices| API
    LOG -->|Latest forecast| API
```

The raw captures let the Python writers catch up after an interruption. The tickerplant journals serve a separate purpose. When the real-time database restarts, it replays journaled events before accepting live updates.

The dashboard requests five minutes of price history over HTTP and merges it with incoming WebSocket updates. FastAPI reads forecasts from SQLite, so opening another dashboard does not trigger another model run.

## Model evaluation

Training starts with a dummy classifier and logistic regression with standardized inputs. The [walk-forward evaluation](ml/walk_forward.py) compares models across successive time periods, including class-weighted logistic regression and random forests. Each fold trains on earlier observations and evaluates on later ones. Rows whose 10-second labels cross a split boundary are excluded to keep future prices out of training.

## Project layout

- [ingestion/](ingestion/) collects and validates Kraken events and writes them to q.
- [q/](q/) manages journals, real-time and historical tables, feature calculations, and labels.
- [ml/](ml/) trains, evaluates, saves, and runs classifiers.
- [api/](api/) serves market data, predictions, and health checks.
- [frontend/src/](frontend/src/) contains the React components and TypeScript stream handlers.
- [scripts/](scripts/) launches services and generates datasets.
- [tests/](tests/) covers ingestion, market features, dataset construction, and model evaluation.

## Setup

Use Bash on Linux or WSL2 with Python, Node.js, npm, and a working installation of kdb+/q. Make sure `q` is on your PATH and that your KX license supports the q and PyKX operations you use. The launcher expects a virtual environment named `.venv` in the repository root.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install pykx websockets numpy pandas scikit-learn joblib fastapi 'uvicorn[standard]'
npm ci --prefix frontend
```

The Python dependencies above are unpinned. Market data and trained models are generated locally under `data/`.

### Run the dashboard

If you already have the model configured in [scripts/start_live.sh](scripts/start_live.sh), run this from the project root.

```sh
bash start.sh
```

Open the [dashboard](http://127.0.0.1:5173/) or [interactive API docs](http://127.0.0.1:8000/docs). Press Ctrl+C in the launcher terminal to stop the services.

### Train your first model

The dashboard launcher defaults to `data/models/logistic_regression_v5.joblib`. On a fresh clone, build a model before launching the dashboard.

1. Run `bash scripts/start_pipeline.sh` to start the q services and Kraken collectors. Leave it running while trades and quotes accumulate.
2. In a second terminal, activate the same environment and run the commands below. The generator requests the last hour of real-time data. Allow enough history for chronological splits and multiple classes in the training set.
3. Replace `btc_usd_v1` with the dataset name printed by the generator if it differs.

```sh
source .venv/bin/activate
python scripts/generate_dataset.py --minutes 60
python -m ml.train data/datasets/btc_usd_v1 --save-model
```

Set the default model path in [scripts/start_live.sh](scripts/start_live.sh) to the saved logistic regression file. Stop the collection pipeline with Ctrl+C before running `bash start.sh` so the two launchers do not compete for the same ports.
