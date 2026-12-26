# Architecture

ROADGUARD AI is a local-first, three-tier web application. A single FastAPI process serves both the JSON API and the compiled React SPA, backed by SQLite and four scikit-learn models trained on synthetic data. No external services are required, apart from OpenStreetMap tile requests made by the browser when a Leaflet map is visible.

## 1. System overview

```text
Browser (React SPA, PWA service worker, Leaflet)
   |  HTTPS/HTTP: /api/* JSON + Bearer token
   |  static: /, /assets/*, /sw.js, /manifest.webmanifest, /icons/*
   v
FastAPI application (backend/app/main.py)
   |-- /api routers (61 endpoints)
   |     auth, users, reports, near_miss, sensors, risk, incidents,
   |     notifications, analytics, admin, demo, health
   |-- Services (domain logic, state machines, aggregation, audit)
   |     risk_service, sensor_service, incident_service, demo_service,
   |     notification_service, audit
   |-- ML package (training, inference, registry, forecasting, clustering)
   |     risk_model, near_miss_model, motion_model, suspicion_model
   |-- SQLAlchemy 2 ORM + SQLite (backend/data/roadguard.db)
   |-- Joblib artifacts + model_registry.json (backend/app/ml/artifacts)
   `-- Static SPA mount (/assets) + catch-all fallback -> frontend/dist/index.html
```

### Runtime request flows

**Production (`Start.bat`)**: FastAPI listens on `127.0.0.1:8000`. API calls hit `/api/*`. Non-API paths are handled by the SPA catch-all: `/assets/*` is served by a `StaticFiles` mount if `frontend/dist` exists at startup, and any other unmatched GET path returns `frontend/dist/index.html` so client-side routes such as `/emergency` work on refresh. Requests for missing `/api/*` paths return JSON 404s rather than HTML.

**Development (`Start-Dev.bat`)**: Vite serves the SPA with hot module replacement on `5173` and proxies `/api` to uvicorn on `8000`. CORS defaults allow both localhost and 127.0.0.1 origins.

**Startup (`lifespan`)**: `initialize_database()` creates tables via `Base.metadata.create_all`, calls `ensure_models_trained()` to confirm artifacts exist and were produced with the active Python/NumPy/scikit-learn/joblib versions (retraining automatically if not), then seeds the demo workspace if the `users` table is empty.

## 2. Backend structure

```text
backend/app/
|-- main.py            FastAPI app, lifespan, CORS, SPA/static serving, error envelopes
|-- config.py          Settings from environment, data dirs, persisted secret key
|-- database.py        SQLAlchemy engine, SessionLocal, Base, init_db
|-- models.py          16 ORM tables
|-- schemas.py         Pydantic v2 request/response models
|-- serializers.py     ORM -> API response shaping
|-- security.py        PBKDF2-SHA256 hashing, HS256 JWT creation/verification
|-- deps.py            DbSession, CurrentUser, AdminUser, OptionalUser dependencies
|-- seed.py            Deterministic seed data, demo accounts, model bootstrap
|-- routers/           HTTP layer only: validation, authz checks, commit/rollback
|   |-- _common.py     Shared helpers (auth scope, not-found handling)
|   |-- auth.py, users.py, reports.py, near_miss.py, sensors.py, risk.py,
|   |   incidents.py, notifications.py, analytics.py, admin.py, demo.py
|-- services/          Stateful business logic, reusable across routers/tests
|   |-- risk_service.py      Feature aggregation, recompute, hotspots, forecasts
|   |-- sensor_service.py    Sessions, dedupe, ingest pipeline, alerts, feedback
|   |-- incident_service.py  State machine, priority, simulated dispatch, timeline
|   |-- demo_service.py      Four scripted scenarios, workspace reset
|   |-- notifications.py     In-app notification creation/read state
|   `-- audit.py             Admin/action audit trail
|-- ml/                Pure ML/data-science code, no HTTP concerns
|   |-- synthetic.py         Deterministic synthetic sensor windows and helpers
|   |-- features.py          Window feature extraction (peaks, RMS, jerk, tilt, free fall)
|   |-- risk_model.py        Heuristic factors + logistic pattern prior + explanations
|   |-- near_miss_model.py   Random Forest conflict classifier + feature encoding
|   |-- motion_model.py      Isolation Forest anomaly score for sensor windows
|   |-- suspicion_model.py   Rules, logistic fusion model, false-positive caps
|   |-- forecasting.py       Damped weighted linear-trend forecast + uncertainty bands
|   |-- hotspots.py          Haversine DBSCAN clustering + cluster scoring
|   |-- registry.py          Artifact paths, registry metadata, version self-healing
|   `-- train.py             Trains all four models and writes registry
`-- tests/             51 pytest tests using an isolated temporary SQLite database
```

### Layer responsibilities

- **Routers** are thin: they authenticate/authorize, validate payloads through Pydantic, call one or more services/models, commit, and shape responses. Ownership scoping (a regular user sees only their incidents/sessions; admins can see all; moderation and analytics/admin routes require `AdminUser`) lives here and in `_common.py`.
- **Services** own multi-step domain logic and are the only place that mutates cross-table state such as incident timelines, assignment progress and risk refreshes.
- **ML modules** expose small, testable functions plus model caches. Artifacts are cached in memory with the file's `mtime` as stamp, so retraining invalidates caches without restarting the process (`registry.clear_caches()` is called after training).
- **Serializers** translate ORM objects and computed fields (e.g. `confirmation_overdue`, enrichment of events) into response models.

## 3. Domain flows

### PREVENT: from community signal to explainable risk

1. A user submits a hazard report or near-miss report with optional coordinates, `location_text` and optional `client_event_id`.
2. Duplicate `client_event_id` submissions return the existing record with `duplicate: true` (safe for offline retries).
3. Coordinates are matched to the nearest road segment within 0.4 km (`risk_service.assign_segment`); otherwise the explicit `segment_id` is used.
4. Near-miss reports pass through the five-class Random Forest classifier (`pattern`, `pattern_confidence`, `probabilities`, `key_factors`).
5. The affected segment's risk score is recomputed inside the same request/transaction: context is gathered, features are built, the hybrid risk model scores it, a daily snapshot is upserted, and `risk_delta`/updated `segment_risk` are returned.
6. Hotspots (`GET /api/risk/hotspots`) cluster active hazards and non-rejected near-misses from the last N days with haversine DBSCAN. Forecasts (`GET /api/risk/forecast`) fit a damped, exponentially weighted linear trend over up to 21 daily snapshots and project up to 14 days with widening uncertainty bands.
7. Admin moderation (`PATCH .../status`) can verify, reject or resolve reports and triggers a recompute for the segment.

### PROTECT: sensor window to suspicion, never automatic "crash"

1. Client starts a monitoring session (`POST /api/sensors/sessions`) in a mode (`two_wheeler`, `pedestrian`, `bicycle`, `car`) with source `simulation` or `live`. Live source requires `sensor_monitoring_consent`.
2. Client sends a window (`POST /api/sensors/events`) containing timestamped 3-axis accelerometer (g) and gyroscope (deg/s) samples plus optional speed, previous speed, post-immobility seconds and location. The SPA generates these windows from the browser's motion sensors where available, from synthetic templates for simulation, or replays queued windows.
3. `sensor_service.ingest_window` deduplicates on `client_event_id`, enforces consent and location acknowledgement (`location_permission_ack`) for live data, assigns a segment and counts nearby community corroboration within 200 m / 30 minutes.
4. `features.extract_window_features` computes peaks, RMS, jerk, tilt change, spike count, free-fall signature and isolation of the spike, plus context flags (moving/stationary, GPS loss, vulnerable mode, night).
5. Three signals are combined:
   - `suspicion_model.rule_classify`: deterministic physics rules produce `normal`, `pothole_jolt`, `hard_braking`, `harsh_cornering`, `device_drop`, `impact_possible` or `impact_strong`.
   - `motion_model.score_anomaly`: Isolation Forest anomaly score 0-100 against normal-riding windows.
   - `suspicion_model.assess`: logistic probability from 19 engineered features, followed by deterministic caps for false-positive-prone classes and output thresholds.
6. Decision logic:
   - `needs_confirmation = suspicion >= 0.15` (unless suppressed).
   - Auto-incident eligible only when `suspicion >= 0.58` **and** rule class is `impact_possible`/`impact_strong`, and the session is not in false-alarm suppression.
   - Auto creation still yields an incident in `awaiting_confirmation` with a 60-second confirmation deadline; it is not a confirmed crash.
   - An alert object is always returned for the window with a `call_emergency_number: "112"` reminder.
7. User feedback on an event (`POST /api/sensors/events/{public_id}/feedback`, `safe_false_alarm` or `dismissed`) is stored on the event; `safe_false_alarm` suppresses auto-escalation for that session for 120 seconds (`false_alarm_suppression_s`). Cancelling a linked incident (`POST /api/incidents/{public_id}/cancel`) also marks its sensor event `safe_false_alarm` and sets the same suppression window. Events flagged during suppression get the suppression context instead of a new incident.

### RESCUE: human-confirmed, simulated dispatch

Incident states and transitions:

```text
(manual or sensor auto-eligible)
        |
        v
awaiting_confirmation --confirm--> confirmed --escalate(operator)--> escalated_simulated --resolve--> resolved
        |                              |                                      |
        +--cancel--> cancelled_false_alarm                                     +--resolve--> resolved
        |
        +--escalate(reason=confirmation_timeout) only if deadline expired
           AND suspicion >= 0.85 --> escalated_simulated (simulated, labelled timeout-auto)
```

- **Create:** manual creation (`POST /api/incidents`) requires a description, location text/coordinates and mode; sensor creation includes the source sensor event. Priority derives from suspicion (`P1` highest).
- **Confirm:** only from `awaiting_confirmation`; records confirmation time and timeline event.
- **Cancel:** allowed from `awaiting_confirmation` or `confirmed`; sets `false_alarm = true`, `cancelled_false_alarm`, applies the session suppression window if linked to a session.
- **Escalate:** from `confirmed` by an operator, or from `awaiting_confirmation` only via `reason=confirmation_timeout` when the deadline has passed and suspicion >= 0.85. It creates simulated assignments for the nearest available responders (ambulance, police, towing and volunteer; highway patrol as available), simulated contact notifications for the user's notify-enabled emergency contacts, timeline entries and a `SIMULATION ONLY` notice.
- **Assignment progress:** `notified -> accepted -> en_route -> on_scene -> completed`; `unavailable` is terminal. Progress can only move forward. Completing all assignments does not auto-resolve; the operator resolves explicitly.
- **Resolve:** allowed from `confirmed` or `escalated_simulated`; marks assignments completed, writes timeline and refreshes segment risk.
- All transitions are transactional: invalid state changes raise `IncidentStateError`, mapped to HTTP 409, and the transaction rolls back.

## 4. Frontend architecture

- **Stack:** React 18 + TypeScript + Vite 5 + React Router 6. No component library, no chart library and no icon package; icons are inline SVG React components and charts are hand-built SVG/CSS. Fonts (Manrope variable, DM Mono) come from Fontsource packages bundled by Vite.
- **Entry:** `main.tsx` imports fonts and `styles.css`, mounts `<App />`, and registers `/sw.js` only in production builds.
- **Providers:** `AuthProvider` (token in `localStorage` key `roadguard.token`, current user/me refresh, login/logout) -> `ToastProvider` (accessible transient notifications) -> `BrowserRouter`.
- **Routing:** public `/login`; everything else wrapped in `ProtectedRoute` and `Shell` (`OfflineProvider` + `Layout`). Admin-only routes use `ProtectedRoute adminOnly` and redirect non-admins; nav items hide admin-only links for regular users. Unknown paths render `NotFoundPage`.
- **API client (`lib/client.ts`):** typed methods for every endpoint, automatic Bearer header, JSON parsing with structured error messages, 401 handling, query builder, blob download (`apiDownload`) for CSV/JSON exports, and per-resource wrapper functions used by pages.
- **Offline layer:** `OfflineContext` observes `navigator.onLine`; `offlineQueue.ts` persists unsent hazard, near-miss and live sensor-window payloads under `roadguard.offline_queue.v1` with client-generated `client_event_id`s. Pages send queued items when online and show queue counts in History and the top bar.
- **PWA (`public/sw.js`):** precaches the app shell (`/`, `/index.html`, manifest, icons); navigations are network-first with cached `index.html` fallback; same-origin static assets are cache-first with background fill and a 503 offline response. Requests to `/api/*` and non-GET requests are never intercepted/cached.
- **Maps (`MapPage.tsx`):** Leaflet with OpenStreetMap raster tiles, polyline segments colored by risk level, hazard/incident/hotspot layers, map legend and selected-segment detail panels.
- **Styling:** one `styles.css` (~81 kB, ~4,075 lines) using CSS custom properties for a dark navy/emerald "road operations" theme, responsive grids, reduced-motion media query and a print-friendly base.
- **Simulation client logic in Live Monitor:** real `DeviceMotionEvent` capture where the browser and device allow it, synthetic window templates fetched from the backend for simulation mode, signal quality/feature previews, alert cards, and one-tap feedback.

## 5. Security and privacy design

- **Passwords:** PBKDF2-HMAC-SHA256 with 16-byte random salts, 210,000 iterations, constant-time comparison.
- **Tokens:** JWT-shaped HS256 tokens signed with a per-installation random secret stored in `backend/data/.secret_key` (or `ROADGUARD_SECRET_KEY`), 12-hour default TTL, with `sub`, `role`, `email`, `iat`, `exp`, `jti` claims. Inactive users are rejected on every request.
- **Authorization:** ownership checks on incidents, sessions, events, contacts and accounts; admin-only gates on admin, analytics overview/reports/exports, moderation, risk recompute and demo reset. List endpoints expose only the caller's rows unless the caller is an admin or explicitly uses an admin-scoped view.
- **Data minimization:** registration creates only email/name/password; consent flags default to off; live sensor windows require explicit consent; including coordinates requires location acknowledgement; users can export or delete their data.
- **Audit trail:** logins (last_login_at), report moderation, risk recompute, ML retrain, demo resets, incident lifecycle and admin user changes are recorded in `audit_logs` and visible to admins.
- **No real-world side effects:** no SMS, email, push, maps routing, or emergency-service integration exists. Simulated responders and contacts are labelled everywhere and in API responses.

These measures are appropriate for a local hackathon demo. A public deployment would need HTTPS, a stronger token/storage strategy (httpOnly cookies or short-lived access + refresh tokens), rate limiting, CSRF protection, a real auth provider, stricter CORS, Postgres, and a security review.

## 6. Key design decisions

| Decision | Rationale | Trade-off |
| --- | --- | --- |
| Single FastAPI process serves API + SPA | One command (`Start.bat`), no reverse proxy, works offline | Requires rebuilding `frontend/dist` and restarting backend to pick up new hashed assets. |
| SQLite + `create_all` | Zero-ops local demo, easy reset | No migration framework; schema changes require a fresh DB or manual migration. |
| Hand-rolled stdlib JWT + PBKDF2 | No extra runtime dependency, easy to audit | Not a general-purpose auth server; lacks refresh/rotation/revocation lists. |
| Synthetic data only | Ethical, reproducible, zero PII, fast deterministic training | Metrics do not represent real-world performance; explicitly labelled throughout. |
| Heuristic-first risk index with 20% ML blend | Transparent explanations and stable ordering; ML adds a learned pattern prior | Weights are expert-set, not learned from real crash data. |
| Deterministic caps in suspicion fusion | Prevents phone drops, potholes and single spikes from causing false dispatch | Caps are intentionally conservative and reduce recall for unusual real crashes. |
| Human confirmation before dispatch | Safety and trust: one sensor spike never triggers a rescue workflow | Adds up to 60 seconds and requires an operator/user action. |
| Simulated responders stored as DB rows | Demonstrates full dispatch/timeline UI without real integrations | Must be clearly flagged; `is_simulated` is always true. |
| Version-aware model registry | Prevents silent pickle incompatibilities across Python/scikit-learn environments | First run in a new environment pays a one-off ~15-30 s retrain cost. |
| Versioned static assets + network-first navigations | Safe PWA updates; offline shell fallback | Offline visitors may see the last online build until they reconnect. |

## 7. Extensibility

- **New ML model:** add a module under `app/ml/` exposing `train()`, `clear_cache()`, `_load()` and prediction helpers; register it in `train.py` and `registry.clear_caches()`; add metadata to the registry for Admin visibility.
- **New dispatch channel:** replace `_simulated_dispatch` internals with a provider interface while preserving the `is_simulation` flags and notice text, or add a new channel table/outbox.
- **New road network:** replace the seed geometry in `seed.py` or import segments into `road_segments`; risk computation, maps, forecasts and hotspots work from the table.
- **Additional report types:** extend `HazardCreateIn.type`, the frontend form constants and, if relevant, `SURFACE_HAZARD_TYPES`/feature weights in `risk_service.py`.
- **Real-time updates:** the API is request/response only; WebSocket/SSE would be a natural addition for live incident feeds without changing the state machine.
