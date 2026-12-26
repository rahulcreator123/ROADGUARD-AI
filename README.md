# ROADGUARD AI

**Prevent. Protect. Rescue.**

ROADGUARD AI is a camera-independent road safety platform built for a hackathon demonstration. It combines explainable road-segment risk scoring, consent-first smartphone sensor fusion, community hazard and near-miss reporting, and a human-confirmed incident workflow with **simulated** emergency dispatch.

It runs fully locally: FastAPI + SQLite + scikit-learn on the backend, React + TypeScript + Vite on the frontend, Leaflet with OpenStreetMap tiles, and no paid APIs or API keys.

> **Safety notice:** ROADGUARD AI is a demonstration prototype. Risk scores are not validated crash probabilities. Sensor fusion is not a medical or crash-detection device. Emergency dispatch, responder updates and contact notifications are simulated only. In any real emergency, call **112** (or your local emergency number).

---

## The three layers

| Layer | Question it answers | What is implemented |
| --- | --- | --- |
| **PREVENT** | Where is risk building, and why? | 12 Chennai road segments with a transparent 0-100 composite risk index (80% seven-factor heuristic + 20% synthetic-trained pattern prior), factor-by-factor explanations, community hazard reports, a five-class near-miss conflict classifier, DBSCAN hotspots, and 14-day linear trend forecasts. |
| **PROTECT** | Is this rider's motion unusual, and what should happen next? | Consent-gated monitoring sessions, window classification from accelerometer/gyroscope samples plus optional speed, GPS and immobility context, physics rules + Isolation Forest anomaly score + logistic suspicion model, deterministic false-positive caps, one-tap "I'm safe" feedback with temporary suppression, and emergency contacts that are only simulated-notified. A single spike never declares a crash. |
| **RESCUE** | What happens after a crash is suspected? | Incidents start in `awaiting_confirmation`. The rider or an operator confirms or cancels. Confirmed incidents can start a **simulated** dispatch to the nearest simulated responders (ambulance, police, towing, highway patrol, volunteer), with simulated contact notifications, responder progress tracking, a complete timeline, resolution and false-alarm suppression. |

## Feature tour

| Route | Page | Highlights |
| --- | --- | --- |
| `/login` | Sign in | One-click demo account fill, registration, plain-language demo notice. |
| `/` | Dashboard | Greeting, network risk summary, active alerts and incidents, layer shortcuts, one-click demo scenarios. |
| `/monitor` | Live Monitor | Start a simulated or live sensor session, capture a real device window (where supported), send synthetic template windows, inspect classification/suspicion/reasons, mark "I'm safe". |
| `/map` | Risk Map | Leaflet map of road segments, hazards, incident markers and DBSCAN hotspots; click a corridor for the factor breakdown, ML contributions, forecast trend and history. |
| `/report` | Report a Hazard | Geolocated hazard reports (pothole, streetlight, unsafe crossing and more) that feed the segment risk score; works offline via a local queue. |
| `/near-miss` | Near-Miss Journal | Log what almost happened; a Random Forest classifier maps it to a conflict pattern with class probabilities and key factors; feeds risk and hotspot layers. |
| `/rider` | Rider Safety | Consent switches, emergency contacts, personal safety snapshot and recent monitoring events. |
| `/emergency` | Emergency Desk | Confirm/cancel suspected incidents, start simulated dispatch, advance responder assignments, review the timeline, resolve the incident. |
| `/history` | My History | Everything the signed-in user reported, monitored or triggered, plus offline queue items waiting to sync. |
| `/analytics` | Analytics (admin) | Aggregated KPIs and charts for risk, reports, incidents and sensor activity; JSON/CSV exports for summary, hazards, near-misses, incidents and risk. |
| `/admin` | Admin & ML Ops (admin) | User role/active management, ML registry viewer, one-click synthetic retrain, audit log, system info and demo reset. |
| `/settings` | Settings | Profile name, privacy/consent switches, retention preference, data export, account deletion. |

## Demo accounts

Seeded on first run. All passwords are demo-only and publicly documented; never reuse them for real accounts.

| Email | Password | Persona | Seeded state |
| --- | --- | --- | --- |
| `admin@roadguard.ai` | `Admin@2026` | RoadGuard Admin | Admin role: analytics, moderation, user management, ML ops, demo reset. |
| `rider@roadguard.ai` | `Rider@2026` | Meera Rider | Consent + location acknowledgement enabled, two emergency contacts, a resolved incident (`RG-INC-0001`) and a cancelled false alarm (`RG-INC-0002`). |
| `priya@roadguard.ai` | `Priya@2026` | Priya Commuter | One contact and an escalated incident (`RG-INC-0003`) already in simulated dispatch so the Rescue flow can be explored instantly. |
| `arjun@roadguard.ai` | `Arjun@2026` | Arjun Volunteer | No sensor-monitoring consent yet, useful for demonstrating the consent gate. |

The accounts are listed live by `GET /api/demo/accounts` and shown on the login screen.

## Quick start on Windows

Prerequisites: **Python 3.11+** (tested with 3.13 and 3.14), **Node.js 18+** with npm, and an internet connection for the first dependency install. OpenStreetMap tiles need internet access at map view time; the rest of the app runs locally.

1. Double-click **`Setup.bat`**. It creates `backend\.venv`, installs Python and npm dependencies, trains/validates the synthetic ML artifacts for the local Python environment, and builds the frontend.
2. Double-click **`Start.bat`**. It starts the server at <http://127.0.0.1:8000> and opens your browser. API docs are at <http://127.0.0.1:8000/docs>.
3. Optional: double-click **`Run-Tests.bat`** to run backend pytest, frontend typecheck, unit tests and a production build.

| Script | Purpose |
| --- | --- |
| `Setup.bat` | One-time (or repair) setup: venv, dependencies, compatible ML artifacts, frontend build. |
| `Start.bat` | Production-style launch: FastAPI serves the built SPA and API on port 8000. |
| `Start-Dev.bat` | Development launch: uvicorn `--reload` on 8000 plus Vite dev server on 5173 with `/api` proxying. |
| `Run-Tests.bat` | Backend tests, frontend typecheck, frontend unit tests and production build. |

Setup is idempotent. If model artifacts were pickled with a different Python/scikit-learn version, ROADGUARD retrains them automatically for the active environment and records the library versions in `model_registry.json`.

### Manual setup (any OS)

```bash
# Backend
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
python -m app.ml.train

# Frontend
cd ../frontend
npm install
npm run build

# Serve production build + API
cd ../backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

For development, run `uvicorn app.main:app --reload --port 8000` in `backend` and `npm run dev` in `frontend`, then open <http://localhost:5173>.

See [docs/INSTALLATION.md](docs/INSTALLATION.md) for environment variables, troubleshooting and clean-reset instructions.

## Built-in demo scenarios

Available from the Dashboard (and `GET /api/demo/scenarios`). Each changes real state in the local database; use **Admin -> System & demo -> Reset demo data** (or a fresh database) to return to baseline.

| ID | Layer | What happens |
| --- | --- | --- |
| `s1-rising-risk` | PREVENT | Adds four fresh high-severity hazards and two high-severity near-misses on GST Road (`SEG-001`), recomputes risk, and shows the score rise with a `rising` trend. |
| `s2-unusual-motion` | PROTECT | Sends one synthetic unusual-motion window. Suspicion is moderate-to-high and confirmation is requested, but no incident is auto-created. |
| `s3-school-zone-hotspot` | PREVENT | Adds four high-severity near-misses near the Guindy-Velachery School Zone Link (`SEG-003`), forming a dense DBSCAN hotspot and raising segment risk. |
| `s4-crash-workflow` | RESCUE | Sends a crash-like impact window at Guindy Junction. An incident is created in `awaiting_confirmation`; the user then confirms, starts simulated dispatch, advances responders and resolves it. |

## AI at a glance

All models are trained and evaluated on **generated synthetic data only**. Metrics below are synthetic hold-out metrics from the shipped registry (`backend/app/ml/artifacts/model_registry.json`) and are not evidence of real-world performance.

| Model | Approach | Headline synthetic metrics |
| --- | --- | --- |
| **Risk pattern prior** | StandardScaler + Logistic Regression, blended at 20% with the 80% transparent heuristic index | Accuracy 0.7458, F1 0.7979, ROC-AUC 0.8161 on 1,200 hold-out samples |
| **Near-miss pattern classifier** | Random Forest, 180 trees, max depth 10 (5 conflict classes) | Accuracy 0.6567, macro F1 0.5731 on 1,200 hold-out samples (weakest class: speeding conflict) |
| **Motion anomaly detector** | Isolation Forest, 200 trees, contamination 0.08, threshold 55/100 | Synthetic anomaly recall 0.9976, F1 0.9778, normal-window flag rate 0.045 |
| **Accident suspicion model** | StandardScaler + Logistic Regression with engineered interaction features, plus deterministic false-positive caps | Accuracy 0.9056, precision 0.9806, recall 0.6601, F1 0.7891, ROC-AUC 0.937, Brier 0.07 on 1,144 hold-out windows |

The suspicion model is deliberately conservative: auto-incident eligibility requires suspicion >= 0.58 **and** an impact-like rule classification. Device drops and pothole jolts are capped at 0.12, normal riding patterns at 0.30, and isolated spikes at 0.40. Every incident still requires human confirmation; only very high suspicion (>= 0.85) after an expired timeout can be escalated by the system, and that escalation is still simulated.

Read the full methodology in [docs/AI_METHODOLOGY.md](docs/AI_METHODOLOGY.md) and the scoring math in [docs/RISK_SCORING.md](docs/RISK_SCORING.md).

## Safety, privacy and honesty

- **No real dispatch:** responders are seeded rows flagged `is_simulated`; assignment progress is a local state machine. Every dispatch-related response includes a simulation notice and the `112` reminder.
- **Human confirmation first:** sensor windows create incidents only in `awaiting_confirmation`; a single spike never declares a crash.
- **Consent gates:** live sensor sessions and live windows require `sensor_monitoring_consent`; including coordinates in a live window also requires `location_permission_ack`. Registration starts with both off.
- **User control:** account export (JSON) and password-confirmed deletion are built in; contacts and reports are user-scoped.
- **Explicit labelling:** risk scores carry disclaimers; the risk map, ML registry and docs label synthetic data.
- **Offline by design for reporting:** hazard reports, near-miss reports and live sensor windows created while offline are queued in browser storage and synced later; service-worker caching never caches `/api` responses.
- **Local auth:** passwords are hashed with PBKDF2-SHA256 (210,000 iterations, per-user salt); bearer tokens are HMAC-SHA256 JWTs with a 12-hour default lifetime. This is appropriate for a local demo, not a hardened internet deployment.

## Tests and verification

Last verified on 2026-12-26:

- Backend: **51 passed** (`pytest -q`, from `backend`). Includes API, workflow, permissions, export and demo scenario coverage.
- Frontend: **25 passed** in 2 files (`vitest run`: 17 format/utility tests + 8 offline-queue tests).
- `npm run typecheck`: clean.
- `npm run build`: succeeded (single JS bundle ~516 kB, CSS ~82 kB; Vite warns the chunk is larger than 500 kB).
- `Setup.bat` and `Run-Tests.bat` executed successfully on Windows; production SPA/API smoke test executed against uvicorn.
- No browser end-to-end automation was available in the build environment; UI behaviour was validated via typecheck, unit tests, build and HTTP smoke checks.

Details and known gaps are in [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md).

## Tech stack

- **Backend:** Python 3.11+, FastAPI, Uvicorn, SQLAlchemy 2, Pydantic 2, SQLite, scikit-learn, NumPy, joblib, pytest, httpx.
- **Frontend:** React 18, TypeScript, Vite 5, React Router, Leaflet + OpenStreetMap, locally bundled Manrope and DM Mono via Fontsource; no UI kit or chart library.
- **PWA / offline:** web app manifest, generated PNG icons, service worker for the app shell and static assets, localStorage offline queue for reports.
- **ML artifacts:** versioned joblib bundles plus a JSON registry with metrics, coefficients/features, disclaimers and runtime library versions.

## Project structure

```text
ROADGUARD_AI/
|-- Setup.bat / Start.bat / Start-Dev.bat / Run-Tests.bat
|-- backend/
|   |-- requirements.txt
|   |-- app/
|   |   |-- main.py, config.py, database.py, models.py, schemas.py, security.py, seed.py
|   |   |-- routers/   auth, users, reports, near_miss, sensors, risk, incidents,
|   |   |              notifications, analytics, admin, demo
|   |   |-- services/  risk, sensor, incident, demo, notifications, audit
|   |   `-- ml/        synthetic, features, risk_model, near_miss_model,
|   |                  motion_model, suspicion_model, forecasting, hotspots, registry, train
|   |-- tests/         51 pytest tests
|   `-- data/          roadguard.db + .secret_key (generated at runtime)
|-- frontend/
|   |-- src/           pages, components, context, lib, styles.css
|   |-- public/        sw.js, manifest.webmanifest, icons/
|   `-- dist/          production build served by FastAPI
|-- docs/              architecture, schema, API, methodology, testing and demo guides
`-- legacy-prototype/  original single-page prototype preserved for reference
```

## Documentation

| Document | Contents |
| --- | --- |
| [docs/INSTALLATION.md](docs/INSTALLATION.md) | Setup scripts, manual install, environment variables, reset and troubleshooting. |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | System design, request flows, module responsibilities, frontend/offline design, security. |
| [docs/DATABASE_SCHEMA.md](docs/DATABASE_SCHEMA.md) | All 16 tables, key columns, relationships, status values, seed counts. |
| [docs/API.md](docs/API.md) | All 61 API endpoints, auth/permission rules, key payloads and examples. |
| [docs/AI_METHODOLOGY.md](docs/AI_METHODOLOGY.md) | Synthetic data, model algorithms, features, splits, metrics, explainability, false-positive filters. |
| [docs/RISK_SCORING.md](docs/RISK_SCORING.md) | Exact composite formula, factors, feature aggregation, score bands, confidence, trends, forecasts, hotspots. |
| [docs/TESTING_REPORT.md](docs/TESTING_REPORT.md) | Commands, results, smoke-test coverage, compatibility fix, gaps. |
| [docs/LIMITATIONS.md](docs/LIMITATIONS.md) | What the prototype does not do and what must be validated before any real use. |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Realistic next steps from prototype to field pilot. |
| [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) | Timed judging walkthrough with exact accounts and clicks. |
| [docs/PRESENTATION.md](docs/PRESENTATION.md) | Slide-by-slide pitch outline with speaker notes. |

The `legacy-prototype/` folder contains the original static prototype and its own README. It is not used by the current application.
