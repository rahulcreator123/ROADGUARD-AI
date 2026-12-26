# Roadmap

The current codebase is a complete hackathon prototype (`v1.0.0`): 61 API endpoints, 16 tables, four synthetic-trained models, 13 frontend pages and offline support. The roadmap below moves from demo to responsible field pilot. Priorities assume safety, honesty and reproducibility come first.

## Phase 0 - Demo hardening (done in v1.0.0)

- Full PREVENT / PROTECT / RESCUE flows with human-confirmed, simulated dispatch.
- Explainable risk scores, near-miss classifier, Isolation Forest anomaly score and capped suspicion fusion.
- Synthetic training pipeline, model registry and version-aware automatic retraining.
- PWA shell caching and offline queue for hazards, near-misses and sensor windows.
- 51 backend tests, 25 frontend unit tests, typecheck and production build; Windows one-click scripts.

## Phase 1 - UX, accessibility and demo depth (1-2 weeks)

- Add browser end-to-end tests (Playwright) covering login, demo scenarios, live monitor feedback, incident workflow, admin reset and offline queue flush.
- Run a WCAG 2.2 AA audit (keyboard paths, focus management, screen-reader labels, color contrast on map layers, reduced motion).
- Validate live `DeviceMotionEvent` capture on a device matrix (Android Chrome, iOS Safari, desktop fallbacks); add clear unsupported-browser states and sampling-rate diagnostics.
- Add toast/skeleton polish, empty states and localized number/date formatting; prepare Hindi/Tamil translations behind a simple i18n layer.
- Code-split the frontend bundle (Leaflet and admin/analytics pages via dynamic import) to address the >500 kB chunk warning.
- Add mobile install/PWA walkthrough to the demo script and a printable one-page judge handout.

## Phase 2 - Engineering hardening (2-4 weeks)

- Migrate to PostgreSQL with Alembic migrations; add indexes and query tests at volume.
- Replace startup-only self-heal with explicit model artifact versioning in CI; build a reproducible training container and checksummed artifact releases.
- Move retraining, bulk recomputation and any timeout escalation into a background worker/scheduler (e.g. RQ/Celery/APScheduler) with progress reporting.
- Introduce server-sent events or WebSockets for live incident, notification and responder updates.
- Harden auth: refresh-token rotation or secure httpOnly cookies, rate limiting, lockout, password reset with email verification, admin MFA, CSRF protection, security headers and dependency scanning in CI.
- Add CI pipeline: backend tests + coverage, frontend tests + typecheck + build, dependency audit, secret scan and artifact reproducibility check.
- Add structured logging, request IDs, health/readiness probes and basic metrics.

## Phase 3 - Data and model maturity (requires partnerships and ethics approval)

- Establish a consent-first field data programme: anonymised sensor windows, labelled crash and near-miss reports, road inventory and exposure data.
- Replace synthetic-only training with a documented data card, labelling protocol, train/validation/test splits by geography/time, and external validation.
- Calibrate the risk blend weights and suspicion thresholds using real outcomes; add calibration curves, subgroup performance analysis and drift monitoring.
- Evaluate alternative sensor modalities (vehicle OBD/eCall, dashcams only with privacy safeguards, connected vehicle alerts) and improve recall without unacceptable false alarms.
- Add human review tooling for model updates: shadow mode, challenger/champion evaluation, rollback and an audit trail for model promotions.
- Investigate fairness: ensure low-connectivity or low-reporting areas are not systematically under-scored.

## Phase 4 - Safe pilot integrations

- Partner with local traffic police, road agencies, hospitals or fleet operators for a limited, supervised pilot with explicit consent and ethics/regulatory review.
- Replace simulated dispatch with approved integrations (emergency call routing, verified responder dispatch, SMS/voice gateways) only after legal agreements, redundancy, failover and a kill switch. Keep `112` guidance prominent.
- Add responder-facing and admin-dispatch consoles with role-based access, real availability and ETA integrations, and clinical/operational training for operators.
- Implement retention automation, data subject request tooling, DPIA outputs and incident-reporting processes.
- Define pilot success and stop criteria (false-positive burden, time-to-confirmation, missed-event review, user trust) and publish an honest evaluation.

## Later ideas

- Predictive hotspot forecasting using time-of-day, weather and event context.
- Offline map tiles and low-bandwidth mode for rural corridors.
- Vehicle telematics and fleet dashboards.
- Community corroboration workflows with reputation and abuse prevention.
- Multi-city road network import tools and OSM geometry ingestion.
- Public transparency dashboard on how risk scores are built and how models perform.

## Guiding constraints

- Never present risk scores as validated crash probabilities or crash detection as guaranteed.
- Never claim real dispatch or contact notification without a genuine, legally reviewed integration.
- Human confirmation remains central to rescue escalation; false-positive suppression must stay visible and testable.
- Every model and dataset change must keep disclaimers, metrics and limitations in sync with `model_registry.json` and `docs/`.
