# River Quant Intelligence

Watch BTC/USD move on Kraken and see how a classifier expects the mid-price to change over the next 5 seconds. River collects trades and quotes, computes market features in kdb+/q, and streams prices, predictions, and service health to a React dashboard through FastAPI.

## Dashboard

![BTC/USD dashboard showing a five-second Down forecast and scrolling forecast history](assets/images/btc-dashboard-5s.png)

*Dashed lines mark past five-second forecasts. Green means Up, red means Down, and gray means Neutral. Each line scrolls off the chart after five minutes.*

## BTC/USD results

The five-second calibrated logistic regression reached **49.43% mean walk-forward accuracy** against a 43.10% majority baseline. On a later 2,617-row session it reached **55.06%** against 46.96%. We reused that session across experiments, so these results are exploratory. Adjacent one-second rows have overlapping labels.

The sweep compared four classifiers across six horizons (1–120 seconds) and five neutral thresholds (0.25–3 basis points) using five expanding training windows and 26,414 development rows. Each split excludes training labels that reach the next window. The dashboard uses the five-second model.

| Model | Horizon | Neutral band | Later accuracy | Macro F1 |
| --- | ---: | ---: | ---: | ---: |
| [Calibrated logistic regression](data/models/calibrated_5s_v1.joblib) | 5 s | ±0.25 bp | 55.06% | 0.377 |
| [Tuned logistic regression](data/models/tuned_accuracy_v1.joblib) | 10 s | ±1 bp | 46.50% | 0.336 |
| [Tuned random forest](data/models/tuned_macro_v1.joblib) | 10 s | ±1 bp | 45.29% | 0.345 |

The 10-second comparison used 28,107 development rows and 2,727 later rows. The original six-feature logistic regression scored 45.76% on those same rows. The tuned logistic model never predicted Neutral there. The forest recognized 13 of 418 neutral outcomes.

For the five-second target, two-stage classification reached 54.64%, standard logistic regression 54.45%, soft voting 54.03%, and five extra activity and price features 53.88%. Calibration increased accuracy but worsened log loss from 0.8673 to 0.8726 on matched training data. Treat the displayed probabilities as experimental.

## Video

https://github.com/user-attachments/assets/12d20c86-9b2f-4571-85ad-3e1214987ba3

## Read the forecast

![Bitcoin price and ten-minute change alongside spread, momentum, volatility, and three forecast probabilities](assets/images/forecast-cards.png)

*Up leads at 38.7%, just ahead of Down at 35.0%. Neutral accounts for the remaining 26.3%. These probabilities describe a single forecast, not historical accuracy.*

The Bitcoin card shows the ten-minute price change. The middle card shows the bid–ask spread alongside 60-second momentum and volatility. The prediction card shows how the model divides probability among three outcomes.

Over five seconds, a mid-price change above +0.0025% is **Up**, below −0.0025% is **Down**, and inside the band (including both endpoints) is **Neutral**. River logs predictions in SQLite and places no orders.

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

Follow a Kraken event from the top down. The live path scores the latest feature row every five seconds. The training path uses recorded events to build labeled examples and produces the model that live inference loads.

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
        DATA["q features and five-second labels"] --> SPLIT["Chronological splits"]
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

Training starts with a dummy classifier and logistic regression with standardized inputs. The [walk-forward evaluation](ml/walk_forward.py) compares models across successive time periods, including class-weighted logistic regression and random forests. Each fold trains on earlier observations and evaluates on later ones. Rows whose labels cross a split boundary are excluded to keep future prices out of training.

### Bundled models

The [default calibrated model](data/models/calibrated_5s_v1.joblib) and both tuned models require local Kraken trade and quote captures alongside q features. The collectors create these files under `data/raw/`. Allow at least 60 seconds of uninterrupted coverage after startup. The logistic pipelines select 20 of 23 inputs and the forest uses all 23. The [legacy 10-second model](data/models/logistic_regression_v5.joblib) uses six q features.

The loader checks exact versions. The bundled files use Python 3.15.2, scikit-learn 1.9.1, NumPy 2.5.5, SciPy 1.18.1, pandas 3.1.1 and joblib 1.6.0. Only load joblib files from trusted sources.

## Project layout

- [config/](config/) defines runtime defaults and validates local and environment overrides.
- [ingestion/](ingestion/) collects and validates Kraken events and writes them to q.
- [q/](q/) manages journals, real-time and historical tables, feature calculations, and labels.
- [ml/](ml/) trains, evaluates, saves, and runs classifiers.
- [api/](api/) serves market data, predictions, and health checks.
- [frontend/src/](frontend/src/) contains the React components and TypeScript stream handlers.
- [scripts/](scripts/) launches services and generates datasets.
- [tests/](tests/) contains pytest unit, integration, system and performance suites. Frontend tests live alongside the components and in [frontend/tests/](frontend/tests/).

## Setup

Use Bash on Linux or WSL2 with Python, Node.js, npm, and a working installation of kdb+/q. Make sure `q` is on your PATH and that your KX license supports the q and PyKX operations you use. The launcher expects a virtual environment named `.venv` in the repository root.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install pykx websockets numpy pandas scikit-learn joblib fastapi 'uvicorn[standard]'
npm ci --prefix frontend
```

The Python dependencies above are unpinned. Match the versions above to use the bundled models. Market data and additional checkpoints stay local.

### Configure the services

The examples and diagram use the defaults in [config/defaults.json](config/defaults.json). You can start River without creating a configuration file. To change settings on your machine, create `config/local.json` and include only the keys you want to change. Git ignores this file.

For example, this moves the RDB, API and dashboard to three different ports.

```json
{
  "network": {
    "rdb_port": 6001,
    "api_port": 8100,
    "frontend_port": 5273
  }
}
```

Restart with `bash start.sh` and open [the dashboard on port 5273](http://127.0.0.1:5273/). Both the HTTP and WebSocket proxies will connect to the API on port 8100. The launcher prints the active URLs.

| Key under `network` | Default | Service |
| --- | ---: | --- |
| `tp_port` | 5010 | Tickerplant |
| `rdb_port` | 5001 | Real-time database and standalone `start_db.sh` |
| `hdb_port` | 5012 | Historical database |
| `rollover_port` | 5013 | Rollover |
| `api_port` | 8000 | FastAPI |
| `frontend_port` | 5173 | Vite dashboard |

Use six distinct integer ports from 1 to 65535. The local stack uses `network.host` (default `127.0.0.1`) for client connections and the web servers. Use a loopback IPv4 address or `localhost`. The q launchers set the listening port with `-p`.

**Override order** from highest to lowest is an explicit command-line argument where supported, an environment variable, `config/local.json`, then `config/defaults.json`. Use `RQI_<SECTION>_<KEY>` in uppercase for any setting. For example, to change the API port for one dashboard run, use `RQI_NETWORK_API_PORT=8100 bash start.sh`. Export the same variables in any separate terminals that run clients. A standalone command's `--port` affects only that command.

Run this command from the repository root to check all six ports without starting services.

```sh
python3 -m config
```

The q scripts and Vite call the same Python loader at startup, so keep `python3` on your PATH even when using `npm run dev`. Restart processes after changes. Rebuild the frontend to update browser preferences in a production build.

| Section | What it controls |
| --- | --- |
| `paths` | Data root and SQLite prediction log |
| `pipeline` | Startup deadline, readiness polling and rollover interval |
| `exchange` | Kraken WebSocket URL and symbol. Only BTC/USD is supported |
| `ingestion` | Retry delays, connection and query timeouts, polling and file rotation size |
| `inference` | Model file, polling interval and maximum decision lag |
| `api` | Feed and prediction freshness thresholds and streaming intervals |
| `frontend` | Chart history (1–3,600 seconds), refresh interval and WebSocket retry delays |

**Storage** follows `paths.data_dir`, which defaults to `data` relative to the repository root. Raw captures, journals, recovery indexes, archives, logs, datasets and newly trained models use directories under that root. Stop all services before switching roots. An empty directory starts a fresh history. Changing the setting leaves existing files in place.

Relative `paths.prediction_log` values resolve under the data root. Relative `inference.model` values resolve under the repository root so the bundled model remains available with a fresh data directory. Absolute paths work for both. The model artifact determines the forecast horizon and feature requirements.

### Run the dashboard

Run the bundled calibrated model from the project root.

```sh
bash start.sh
```

Open the [dashboard](http://127.0.0.1:5173/) or [interactive API docs](http://127.0.0.1:8000/docs). Press Ctrl+C in the launcher terminal to stop the services.

### Train a baseline

New datasets default to five seconds and ±0.25 bp. These steps train an uncalibrated baseline. The bundled model uses a separate chronological calibration split.

1. Run `bash scripts/start_pipeline.sh` to start the q services and Kraken collectors. Leave it running while trades and quotes accumulate.
2. In a second terminal, activate the same environment and run the commands below. The generator requests the last hour of real-time data. Allow enough history for chronological splits and multiple classes in the training set.
3. Replace `btc_usd_v1` with the dataset name printed by the generator if it differs.

```sh
source .venv/bin/activate
python scripts/generate_dataset.py --minutes 60
python -m ml.train data/datasets/btc_usd_v1 --save-model
```

Stop the collection pipeline with Ctrl+C before running `bash start.sh` so the launchers do not compete for ports. The dashboard continues to use the bundled calibrated model.

## Testing

### Run the portable checks

From the repository root, use an existing `.venv` or create one with `python3 -m venv .venv`. The hosted workflow uses Python 3.15 and Node.js 26. These checks need no KX installation, captured market data or exchange credentials.

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
make test-core
npm ci --prefix frontend
make test-frontend
```

The Python tests use pytest. The frontend uses Vitest and Testing Library for React components, history merging and reconnection behavior. To run a single Python module, use a command such as `.venv/bin/python -m pytest tests/unit/ml/test_walk_forward.py -q`.

### Run with q and PyKX

Complete [Setup](#setup) and install the development dependencies above. For the browser test, install Playwright's Chromium headless shell and its system libraries once. On Linux or WSL this may ask for administrator access.

```sh
(cd frontend && npx playwright install --with-deps chromium --only-shell)
make test-all
```

| Command | What runs |
| --- | --- |
| `make test` | Default pytest suite, including available q and PyKX checks. Missing optional dependencies produce skips. |
| `make test-unit` | Unit tests for configuration, ingestion, ML, API and scripts. |
| `make test-integration` | Integration tests including persistence, replay, model reports and HTTP/WebSocket routes. |
| `make test-q` | Tests marked for standalone or embedded q, including recovery and rollover. |
| `make test-api` | API unit tests and in-process FastAPI tests with an isolated database adapter. |
| `make test-system` | Supervised services, collector reconnection, live forecasts and recovery after restart. |
| `make test-e2e` | Playwright checks the dashboard in Chromium against the running test stack. |
| `make test-all` | Default pytest, frontend, system and browser suites in sequence. Allow a few minutes. |

The system and browser fixtures start their own services on loopback ports. A local WebSocket server simulates Kraken trades and quotes. The fixtures use temporary storage and a model trained from synthetic data. Stop any existing Vite dashboard in this checkout first. Run system, browser and benchmark commands one at a time because Vite allows only one dev server per project.

### Coverage and benchmarks

- `make coverage` measures Python line and branch coverage for the default pytest suite. Open `htmlcov/index.html` or use `coverage.xml`. This report excludes q source and services launched as separate processes.
- `make coverage-core` measures just the portable Python subset. `npm --prefix frontend run coverage` writes the frontend report to `frontend/coverage/index.html`.
- `make test-performance` runs the benchmarks separately on a machine with the full stack installed. It writes samples to `.benchmarks/latest.json` and prints p50, p95 and p99 timings for decoding, inference, q operations, replay and API delivery. Compare runs on the same machine under similar load.

[GitHub Actions](.github/workflows/tests.yml) runs Ruff on the Python tests, portable Python coverage, frontend lint, Vitest coverage and the production build on pushes and pull requests. It uploads both coverage reports. Run the licensed integration checks, system tests, Chromium and benchmarks locally.
