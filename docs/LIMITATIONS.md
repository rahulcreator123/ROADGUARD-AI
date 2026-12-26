# Limitations and Responsible-Use Notes

ROADGUARD AI is a hackathon demonstration, not a certified safety product. This document lists what it deliberately does not do and what would be required before any real-world pilot.

## 1. Machine learning and statistics

- **All training and evaluation data is synthetic.** The risk prior, near-miss classifier, motion anomaly detector and suspicion model were trained on generated data with fixed seeds. Metrics in `model_registry.json` are synthetic hold-out metrics and say nothing about real-world sensitivity, specificity or calibration.
- **Near-miss classifier accuracy is modest** (synthetic accuracy 0.6567, macro F1 0.5731). The `speeding_conflict` class in particular has very low recall (0.097) and should not be presented as reliable.
- **Risk scores are not crash probabilities.** The 0-100 index is 80% expert-designed heuristic and 20% a synthetic-trained pattern prior. Weights, decay constants and saturation constants were chosen for explainability and demo behaviour, not estimated from crash data.
- **Suspicion recall on synthetic data is intentionally conservative** (0.6601 at high precision 0.9806) because false-positive caps suppress several impact-like patterns. Real crashes that look like pothole jolts, phone drops or isolated spikes may be capped and require manual reporting.
- **Forecasts are linear extrapolations** of at most 21 daily snapshots with an 80% interval based on in-sample residual spread. They do not model seasonality, weather, events, roadworks or traffic volume, and should not be used for planning.
- **Hotspots depend on report density**, not exposure. A quiet road with few reporters can look safer than a busy road with an engaged community; DBSCAN parameters (`eps_km`, `min_samples`, `days`) materially change clusters.
- **No drift detection, calibration monitoring or bias testing.** Real deployment would require field validation, calibration curves, subgroup performance analysis, human-factors testing and ongoing monitoring.

## 2. Sensors and crash detection

- The system observes **smartphone motion windows**, not vehicles. Phone placement (pocket, mount, bag), device model, sampling rate and browser throttling strongly affect signals.
- **Live capture is best-effort:** it relies on `DeviceMotionEvent`/geolocation permissions, usually requires HTTPS or `localhost`, and varies by browser/OS. Desktop browsers generally lack motion sensors, so the UI offers synthetic windows and a template-based simulation mode.
- **Sensor fusion is not a crash detector.** It flags suspicious patterns and requests confirmation. It cannot detect many real emergencies (e.g. a phone ejected from the vehicle, a rider incapacitated before confirming, low-speed incidents, pedestrians without phones).
- **GPS may be absent or stale.** When a window lacks coordinates, the session's last known position is used or the incident shows "Location not available". Accuracy is whatever the browser reports.
- **Suppression can hide repeat events.** After an "I'm safe" feedback or cancellation, auto-incident creation is suppressed for that session for 120 seconds. This reduces alert fatigue but could delay a real second event in the same window.

## 3. Emergency workflow

- **All dispatch is simulated.** No ambulance, police, hospital, towing service or emergency contact is contacted. Responders are seeded database rows flagged `is_simulated`; ETA and assignment progress are local state changes, not routing or real unit availability.
- **No background escalation worker.** Timeout escalation (`reason=confirmation_timeout`) requires an API call after the deadline (and suspicion >= 0.85). There is no daemon that watches deadlines or sends real alerts. Existing `confirmation_overdue` fields let clients display overdue state.
- **Priority levels are heuristic** and not clinically or operationally validated.
- **Notifications are in-app / simulated records.** There is no SMS, email, push notification or phone-call integration. Contact notifications on dispatch are recorded locally with simulated status and do not leave the machine.
- **Users must always be able to reach real emergency services.** The UI repeats "Call 112 in a real emergency", but ROADGUARD AI must never be presented to the public as a replacement for emergency calling or a vehicle's eCall system.

## 4. Security and privacy

- **Local-demo authentication:** custom HS256 tokens are stored in browser `localStorage`, which is readable by any script running on the origin. There is no refresh-token rotation, revocation list, account lockout, MFA, email verification, password reset or rate limiting.
- **Default demo credentials are public.** Seeded accounts use documented passwords; never expose a seeded instance to the internet.
- **Local secret:** the token-signing key is stored in `backend/data/.secret_key` unless `ROADGUARD_SECRET_KEY` is set. Anyone with filesystem access can forge tokens.
- **No HTTPS termination** is provided. Running live capture on a phone typically requires HTTPS (or browser flags); deploy behind a TLS proxy for any device testing beyond localhost.
- **CORS is permissive for local development** (localhost/127.0.0.1 origins on ports 5173 and 8000).
- **User deletion anonymises community reports** by nulling user links rather than deleting them; this is a product choice that may not match privacy regulations. `data_retention_days` is stored but not enforced by any scheduler.
- **No field-level encryption, PII minimisation audit or data-processing agreement** exists. Real deployments would require a DPIA, consent records, retention jobs and secure hosting.
- **Audit logs are application-level only** and can be altered by anyone with database file access.

## 5. Application and operations

- **SQLite + `create_all` only:** single-process local use; no migrations, connection pooling for scale, backups, replication or concurrent-write tuning. Admin retraining and risk recomputation run synchronously inside HTTP requests and can briefly block the event loop with concurrent users.
- **No background jobs or real-time channels:** notifications and timelines update on refresh/polling; there are no WebSockets, email queues or scheduled tasks.
- **No browser end-to-end test suite** is included; verification relies on 51 backend tests, 25 frontend unit tests, TypeScript checks, a production build and manual/HTTP smoke checks.
- **PWA service worker caches the app shell**, so users who are offline see the last successfully loaded build; API data is never cached, so offline screens are limited to shell UI plus locally queued submissions.
- **Map tiles require internet** and are subject to OpenStreetMap's tile usage policy; no offline map tiles are bundled.
- **Single language (English)** and a single visual theme; no formal WCAG audit or screen-reader testing has been performed, and mobile live capture has not been validated on a matrix of physical devices.
- **`legacy-prototype/`** is kept for provenance and is not wired into the current app; its old instructions do not apply.

## 6. What would be needed before a real pilot

1. Ethically sourced, consented, labelled field data (crash reports, near-misses, sensor traces) with calibration and external validation; independent safety/ethics review.
2. Field testing of sensor placement, device diversity, battery/bandwidth use, false-positive rates and user response times.
3. Real integrations (emergency services, SMS/voice gateways, maps/routing, hospital/responder systems) only via formal partnerships and after replacing all simulation labels and flows; a kill switch and manual fallback always available.
4. Hardened security: HTTPS, secure cookie or short-lived token model, secrets management, rate limiting, lockouts, MFA for admins, dependency scanning, backups, audit immutability.
5. Production data layer and background processing: PostgreSQL, migrations, job queue/scheduler for timeouts and retention, observability, alerting and incident response.
6. Regulatory and privacy compliance: DPIA, consent management, retention enforcement, data subject rights, accessibility audit (e.g. WCAG 2.2 AA), and clear public communication that the product does not replace emergency services.
