# Installation and Operation Guide

ROADGUARD AI is designed to run locally on a laptop with no paid services, no API keys and no external database server. An internet connection is needed once to install dependencies and later to load OpenStreetMap map tiles; the UI fonts are bundled locally.

## 1. Prerequisites

| Requirement | Minimum | Tested with |
| --- | --- | --- |
| Windows | Windows 10/11 (for `.bat` scripts) | Windows with PowerShell 5.1 / cmd |
| Python | 3.11+ | 3.13.7 (system) and 3.14.0 (project venv created by Setup.bat) |
| Node.js + npm | Node 18+, npm 9+ | Node v24.20.0, npm 11.19.0 |
| Disk | ~600 MB for venv, node_modules and build output | - |
| Browser | Current Chrome, Edge or Firefox | Leaflet and PWA features require a modern browser |

macOS and Linux work with the manual commands below; the `.bat` files are Windows-only.

## 2. Windows one-click workflow

All scripts live in the repository root and resolve paths relative to themselves, so they work from any current directory and from paths containing spaces.

### Step 1: `Setup.bat`

Performs five steps and is safe to re-run:

1. Creates the Python virtual environment at `backend\.venv` if missing. It prefers `py -3`, falling back to `python`.
2. Upgrades pip and installs `backend\requirements.txt` into the venv.
3. Runs `app.ml.registry.ensure_models_trained()` in the venv. If the four joblib artifacts are missing, or were pickled with a different Python major.minor / NumPy / scikit-learn / joblib version, all four models are retrained on synthetic data with fixed seeds and the registry is updated with the runtime versions.
4. Runs `npm install` in `frontend\`.
5. Runs `npm run build` so `frontend\dist` is ready to be served by FastAPI.

On a cold start this takes roughly 1-3 minutes depending on network speed. Model training takes about 15-30 seconds and prints a scikit-learn deprecation warning on newer releases; that warning is harmless.

### Step 2: `Start.bat`

- Verifies the ML artifacts exist and is compatible, training them if needed.
- Builds the frontend automatically if `frontend\dist\index.html` is missing.
- Starts `uvicorn app.main:app` from `backend` on `127.0.0.1:8000`.
- Opens `http://127.0.0.1:8000` in the default browser after a 3-second delay.
- Press `Ctrl+C` in the console window to stop.

The first startup creates `backend\data\roadguard.db`, seeds the demo workspace and creates `backend\data\.secret_key`.

Useful URLs while running:

| URL | Purpose |
| --- | --- |
| <http://127.0.0.1:8000> | Application (SPA served by FastAPI) |
| <http://127.0.0.1:8000/docs> | Swagger UI for all 61 API endpoints |
| <http://127.0.0.1:8000/openapi.json> | Machine-readable OpenAPI schema |
| <http://127.0.0.1:8000/api/health> | Health, seed and model status |

### Step 3: `Start-Dev.bat`

For frontend or backend development:

- Ensures ML artifacts are compatible with the active Python.
- Opens one terminal running uvicorn with `--reload` on port 8000.
- Opens another terminal running Vite on port 5173.
- Opens `http://localhost:5173`; Vite proxies `/api` to `http://127.0.0.1:8000`.

Close both terminal windows to stop the dev servers.

### Step 4: `Run-Tests.bat`

Runs all verification steps and prints `ALL CHECKS PASSED.` or `SOME CHECKS FAILED`:

1. `pytest -q` from `backend` using the venv Python (51 tests).
2. `npm run typecheck` (TypeScript with `--noEmit`).
3. `npm test` (Vitest: 25 tests in 2 files).
4. `npm run build` (TypeScript typecheck + Vite production build).

## 3. Manual setup (Windows, macOS, Linux)

```bash
# 1. Backend
cd backend
python -m venv .venv
# Windows cmd:        .venv\Scripts\activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux:      source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
python -m app.ml.train

# 2. Frontend
cd ../frontend
npm install
npm run build

# 3. Run production-style server
cd ../backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

During development:

```bash
# Terminal 1
cd backend
python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

# Terminal 2
cd frontend
npm run dev
```

Then open <http://localhost:5173>. API requests are proxied to port 8000 by `frontend/vite.config.ts`.

To rebuild the SPA after frontend changes for the production server, run `npm run build` in `frontend`; then restart (or wait for `--reload` to pick up static mounting on next startup) the backend. The backend mounts `/assets` only if `frontend/dist` exists at startup.

## 4. Environment variables

All variables are optional. They are read when the backend process starts, so restart uvicorn after changing them.

| Variable | Default | Purpose |
| --- | --- | --- |
| `ROADGUARD_DATA_DIR` | `backend/data` | Directory for the SQLite database, secret key and runtime data. |
| `ROADGUARD_DB_URL` | `sqlite:///<data_dir>/roadguard.db` | SQLAlchemy database URL. SQLite is the tested configuration. |
| `ROADGUARD_SECRET_KEY` | generated in `<data_dir>/.secret_key` | HMAC key for signing bearer tokens. Set a strong value for shared deployments. |
| `ROADGUARD_MODEL_DIR` | `backend/app/ml/artifacts` | Location of joblib models and `model_registry.json`. |
| `ROADGUARD_FRONTEND_DIST` | `<repo>/frontend/dist` | Built SPA directory served by FastAPI. |
| `ROADGUARD_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000` | Comma-separated allowed origins. |
| `ROADGUARD_TOKEN_TTL_MINUTES` | `720` | Bearer token lifetime in minutes. |
| `ROADGUARD_CONFIRMATION_TIMEOUT_S` | `60` | Confirmation deadline applied to newly created incidents. |
| `ROADGUARD_FALSE_ALARM_SUPPRESSION_S` | `120` | Per-session suppression window after "I'm safe" feedback. |
| `ROADGUARD_AUTO_INCIDENT_THRESHOLD` | `0.58` | Minimum suspicion for an impact-like window to auto-create an incident. |
| `ROADGUARD_NEEDS_CONFIRMATION_THRESHOLD` | `0.15` | Minimum suspicion to request user confirmation. |

Example for cmd.exe:

```bat
set ROADGUARD_TOKEN_TTL_MINUTES=120
Start.bat
```

## 5. Resetting the demo workspace

- **Preferred:** sign in as `admin@roadguard.ai` and use **Admin -> System & demo -> Reset demo data**, or call `POST /api/demo/reset` with an admin token. This reseeds all demo tables and clears prior smoke-test state. Sign in again afterwards if the UI shows a stale session.
- **Full reset:** stop the backend, delete `backend\data\roadguard.db` (and optionally `backend\data\.secret_key`), then start the backend again. Tables are recreated and seeded automatically on startup.
- **ML reset:** delete `backend\app\ml\artifacts\*.joblib` and `model_registry.json` (or click **Retrain models** in Admin), then restart or let startup retrain.
- **Frontend build reset:** delete `frontend\dist` and run `npm run build` in `frontend` (or re-run `Setup.bat`).

## 6. Running tests manually

```bash
cd backend
python -m pytest -q

cd ../frontend
npm run typecheck
npm test
npm run build
```

The backend test fixture points `ROADGUARD_DB_URL` at a temporary SQLite database, so tests do not modify the demo database. Model artifacts are shared from `backend/app/ml/artifacts`; if they are incompatible with the Python environment running pytest, the first test session retrains them for that environment.

## 7. Troubleshooting

| Symptom | Cause and fix |
| --- | --- |
| `ML model artifacts were not found` from `Start.bat` | Run `Setup.bat` first, or run `python -m app.ml.train` inside an activated backend environment. |
| Model load error such as `TypeError: __cinit__() takes exactly 4 positional arguments` | Artifacts were pickled with a different scikit-learn/NumPy/Python version. Current code retrains automatically on startup/tests; you can also delete the `.joblib` files and run `Setup.bat` or `python -m app.ml.train`. |
| `[WinError 10048]` / port 8000 already in use | Stop the other server or find it with `netstat -ano | findstr :8000` then `taskkill /PID <pid> /F`. |
| Frontend opens but API calls fail under `npm run dev` | Ensure the backend is running on port 8000; the Vite proxy targets `http://127.0.0.1:8000`. |
| Map is blank or grey | Leaflet map tiles come from OpenStreetMap and need internet access; segments/markers still render as overlays. |
| npm prints `install-scripts` / `allowScripts` warnings | Environment-specific npm policy notice. The Vite build succeeds as-is; if esbuild binaries are missing, run `npm rebuild esbuild` or approve the esbuild install script according to your npm version. |
| `npm run build` warns the JS chunk exceeds 500 kB | Expected: the single bundle is ~516 kB (~151 kB gzip). It is a warning, not an error. |
| Browser shows an older UI after a rebuild | The service worker serves `index.html` network-first but falls back to cache offline. Hard-refresh (`Ctrl+Shift+R`) or unregister the service worker in browser DevTools -> Application. |
| Session invalid after resetting the database or changing `ROADGUARD_SECRET_KEY` | Sign in again. Tokens are signed with the persisted secret and reference database users. |
| `python` not recognized / `py -3` picks an unexpected version | Install Python 3.11+ and ensure it is on `PATH`. Setup.bat prefers `py -3` then `python`; delete `backend\.venv` to recreate it with a different interpreter. |
| Tests fail on first run in a new environment | Let `seed_database()` run once (start backend or run pytest) so compatible artifacts can be regenerated, then re-run. |

## 8. Moving to another machine

Copy or archive the repository excluding `backend/.venv`, `frontend/node_modules`, `frontend/dist` and `backend/data/*.db` (these are listed in `.gitignore`). Run `Setup.bat` on the target Windows machine; ML artifacts are either reused if library versions match or retrained automatically if they do not. The synthetic training pipeline is fully deterministic for a given library version and seed of 42.
