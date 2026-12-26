# API Reference

ROADGUARD AI exposes **61 JSON endpoints** under `/api`, served by FastAPI at `http://127.0.0.1:8000`. Interactive documentation is available while the server runs:

- Swagger UI: <http://127.0.0.1:8000/docs>
- ReDoc: <http://127.0.0.1:8000/redoc>
- OpenAPI schema: <http://127.0.0.1:8000/openapi.json>

This document summarises authentication, permissions, request/response shapes and examples. The OpenAPI schema is authoritative for every field and constraint.

## Conventions

- **Base URL:** `http://127.0.0.1:8000`
- **Content type:** `application/json` for requests (except multipart-free file downloads).
- **Authentication:** `Authorization: Bearer <access_token>` where `access_token` comes from register/login. Default lifetime is 720 minutes (`ROADGUARD_TOKEN_TTL_MINUTES`). Tokens reference a user id; inactive or deleted users are rejected.
- **Timestamps:** ISO 8601 UTC strings without timezone suffix (naive UTC, e.g. `2026-12-26T15:27:46`).
- **Errors:** JSON `{"detail": "message"}` (FastAPI validation errors use a list in `detail`). Common statuses: `400` invalid operation, `401` missing/invalid token or bad password, `403` forbidden/inactive/consent missing, `404` not found, `409` conflicting state (incident transition, duplicate email), `422` validation error, `500` unexpected error.
- **Permissions column:** `Public` (no token), `User` (any active authenticated user), `Admin` (active user with role `admin`). Regular users are scoped to their own incidents and sessions; admins can view all and perform administration/moderation.
- **Idempotency:** hazard, near-miss and sensor-event creation accept `client_event_id`; repeats return the existing record with `duplicate: true`.
- **Simulation notice:** dispatch, responders and contact notifications are simulated. Every relevant response carries labels and the instruction to call `112` in a real emergency.

### Example: log in and call an endpoint

```bash
curl -s -X POST http://127.0.0.1:8000/api/auth/login ^
  -H "Content-Type: application/json" ^
  -d "{\"email\":\"rider@roadguard.ai\",\"password\":\"Rider@2026\"}"
```

```powershell
$login = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/auth/login `
  -ContentType "application/json" `
  -Body '{"email":"rider@roadguard.ai","password":"Rider@2026"}'
$headers = @{ Authorization = "Bearer $($login.access_token)" }
Invoke-RestMethod -Uri http://127.0.0.1:8000/api/risk/segments -Headers $headers
```

## Endpoint index

| Group | Count | Endpoints |
| --- | --- | --- |
| Health | 1 | `GET /api/health` |
| Auth | 3 | register, login, me |
| Users & privacy | 8 | me, settings, contacts, export, delete |
| Community reports | 4 | hazard create/list/get/moderate |
| Near-miss journal | 4 | create/list/get/moderate |
| Sensors (PROTECT) | 8 | sessions and events |
| Risk (PREVENT) | 6 | segments, recompute, hotspots, forecast, methodology |
| Incidents (RESCUE) | 9 | create/list/map/get and workflow actions |
| Notifications | 3 | list, read one, read all |
| Analytics & exports | 4 | overview, rider, reports, export |
| Admin & ML ops | 6 | users, audit, ML, retrain, system |
| Demo workspace | 5 | scenarios, accounts, window templates, run, reset |
| **Total** | **61** | |

---

## 1. Health

| Method | Path | Access | Description |
| --- | --- | --- | --- |
| GET | `/api/health` | Public | Returns `status` (`ok`/`degraded`), `app`, `tagline`, `version`, `time`, `database`, `models_available`, `demo_mode`, `simulation_notice`. |

## 2. Authentication (`/api/auth`)

| Method | Path | Access | Request | Response |
| --- | --- | --- | --- | --- |
| POST | `/api/auth/register` | Public | `RegisterIn {email, name, password}` | `201 TokenOut`; creates role `user`, default settings; `409` if email exists. |
| POST | `/api/auth/login` | Public | `LoginIn {email, password}` | `TokenOut`; `401` bad credentials, `403` deactivated. Updates `last_login_at`. |
| GET | `/api/auth/me` | User | - | `MeOut {user, settings}`. |

`TokenOut`: `{access_token, token_type: "bearer", expires_in_minutes, user}`. `UserOut`: `{id, email, name, role, is_active, created_at, last_login_at}`. `SettingsOut`: `{share_reports_anonymously, sensor_monitoring_consent, location_permission_ack, notify_emergency_contacts, data_retention_days, demo_mode, updated_at}`.

## 3. Users, consent and privacy (`/api/users`)

| Method | Path | Access | Request | Response |
| --- | --- | --- | --- | --- |
| GET | `/api/users/me` | User | - | `MeOut`; creates settings row if missing. |
| PATCH | `/api/users/me` | User | `ProfileUpdateIn {name}` (2-80 chars after trimming) | `MeOut`. |
| PATCH | `/api/users/me/settings` | User | `SettingsUpdateIn` (all fields optional: consent/privacy booleans, `data_retention_days` 7-3650, `demo_mode`) | `SettingsOut`. Audited. |
| GET | `/api/users/me/contacts` | User | - | `list[ContactOut]`. |
| POST | `/api/users/me/contacts` | User | `ContactIn {name, phone, relation?, notify_on_incident?}` | `ContactOut`; `400` if the user already has 10 contacts. |
| DELETE | `/api/users/me/contacts/{contact_id}` | User | - | `MessageOut`; only own contacts. |
| GET | `/api/users/me/export` | User | - | `application/json` attachment (`Content-Disposition`) containing the user's profile, settings, contacts, hazards, near-misses, sessions, sensor events, incidents and notifications. |
| DELETE | `/api/users/me` | User | `DeleteAccountIn {password}` | `MessageOut`; `401` wrong password; `400` if last active admin. Community reports/incidents remain without user identity. |

There is **no** `GET /api/users/me/settings`; settings are read through `/api/auth/me` or `/api/users/me` and updated with `PATCH /api/users/me/settings`.

## 4. Hazard reports (`/api/reports`)

| Method | Path | Access | Description |
| --- | --- | --- | --- |
| POST | `/api/reports` | User | Create a hazard. Body `HazardCreateIn`: `type` (`pothole`, `damaged_road`, `streetlight`, `obstruction`, `unsafe_crossing`, `waterlogging`, `speed_risk`, `other`), `severity` (`low`/`medium`/`high`), `location_text`, optional `latitude`/`longitude`/`accuracy_m`/`segment_id`/`description`/`client_event_id`. Returns `HazardCreateOut {item, duplicate, risk_delta, segment_risk}`. Assigns nearest segment within 0.4 km and recomputes risk. |
| GET | `/api/reports` | User | Filters: `segment_id`, `type`, `severity`, `status`, `mine` (default `false`), `days` (1-365, default 120), `limit` (1-500, default 200), `offset`. Returns `HazardListOut {items, total}`. Non-admins cannot list rejected reports unless `mine=true`; rejected reports are only visible to their owner and admins. |
| GET | `/api/reports/{public_id}` | User | `HazardOut`; hidden rejected reports return 404 for other users. |
| PATCH | `/api/reports/{public_id}/status` | Admin | Moderate: `StatusUpdateIn {status}` where status is `reported`, `verified`, `rejected` or `resolved`. Returns `HazardOut`; recomputes segment risk; audited. |

`HazardOut`: `id, public_id, type, severity, description, latitude, longitude, accuracy_m, location_text, status, corroboration_count, segment_id, segment_name, source, client_event_id, is_mine, created_at, updated_at`.

## 5. Near-miss journal (`/api/near-miss`)

| Method | Path | Access | Description |
| --- | --- | --- | --- |
| POST | `/api/near-miss` | User | Create a near-miss. Body `NearMissCreateIn`: `context` (`pedestrian_crossing`, `junction`, `curve`, `school_zone`, `highway_merge`, `rural_road`, `market_street`), `involved_party` (`two_wheeler`, `pedestrian`, `cyclist`, `car`, `bus_truck`, `unknown`), `severity`, `location_text`, optional `perceived_speed_kmh`, `hour` (0-23), `lighting` (`daylight`, `dusk`, `night`, `low_visibility`), `description`, coordinates, `segment_id`, `client_event_id`. Returns `NearMissCreateOut {item, duplicate, classifier}`. |
| GET | `/api/near-miss` | User | Filters: `segment_id`, `context`, `pattern`, `severity`, `status`, `mine` (default `false`), `days` (1-365, default 120), `limit` (1-500, default 200), `offset`. Returns `NearMissListOut {items, total}` with the same rejected-report visibility rule. |
| GET | `/api/near-miss/{public_id}` | User | `NearMissOut`. |
| PATCH | `/api/near-miss/{public_id}/status` | Admin | `StatusUpdateIn {status}`; returns `NearMissOut`; recomputes segment risk; audited. |

`NearMissOut` includes `pattern` (`pedestrian_conflict`, `junction_conflict`, `speeding_conflict`, `rural_curve_conflict`, `mixed_traffic_conflict`), `pattern_confidence`, `probabilities`, `key_factors`, `segment_id`, `segment_name`, `is_mine` and timestamps. On create, `classifier` contains `{pattern, pattern_label, confidence, probabilities, key_factors, model_version, mode, disclaimer}`.

## 6. Sensors (`/api/sensors`)

| Method | Path | Access | Description |
| --- | --- | --- | --- |
| POST | `/api/sensors/sessions` | User | Start a session. `SessionCreateIn {mode, source}` where mode is `two_wheeler`/`pedestrian`/`bicycle`/`car`, source is `live`/`simulation`. `live` requires `sensor_monitoring_consent` (403 otherwise). Returns `SessionOut`. |
| GET | `/api/sensors/sessions` | User | `mine` (default `true`), `limit` (1-200, default 50), `offset`. Returns `SessionListOut {items, total}`; admins can pass `mine=false` to see all. |
| GET | `/api/sensors/sessions/{session_id}` | User | `SessionOut`; owner or admin. |
| POST | `/api/sensors/sessions/{session_id}/stop` | User | Ends the session. Returns `SessionStopOut {session, summary}`. |
| POST | `/api/sensors/events` | User | Ingest a sensor window. Body `SensorWindowIn`: `session_id`, optional `client_event_id`, `timestamp`, `latitude`, `longitude`, `gps_accuracy_m`, `speed_kmh`, `prev_speed_kmh`, `post_immobility_s`, `source` (`live`/`simulation`), `note`, and `samples: [{t_ms, ax, ay, az, gx, gy, gz}]` (accelerometer in m/s^2 including gravity; gyroscope in deg/s). Live windows require consent; including coordinates requires `location_permission_ack`. Returns `SensorIngestOut {event, incident, alert, duplicate}`. |
| GET | `/api/sensors/events` | User | Filters: `session_id`, `mine` (default `true`), `classification`, `anomalies_only`, `days` (1-365, default 120), `limit` (1-500, default 100), `offset`. Returns `SensorEventListOut {items, total}`. |
| GET | `/api/sensors/events/{public_id}` | User | `SensorEventOut`; owner or admin. |
| POST | `/api/sensors/events/{public_id}/feedback` | User | Body `SensorFeedbackIn {feedback}` where feedback is `safe_false_alarm` or `dismissed`. Returns `SensorEventOut`; audited. `safe_false_alarm` sets a 120-second suppression window on the source session. |

`SensorEventOut` includes `classification, anomaly_score, is_anomaly, suspicion_score, suspicion_level, needs_confirmation, features, explanation` (`reasons`, model contributions, applied caps, thresholds, disclaimer), optional `incident_public_id`, `user_feedback`, location/speed context and `source`.

`alert` (or null) has `{level, title, message, requires_confirmation, incident_public_id, call_emergency_number: "112"}`.

**Window processing summary:** classification rules -> anomaly score -> suspicion model -> deterministic caps; `needs_confirmation` at suspicion >= 0.15; an incident is auto-created only when suspicion >= 0.58 and classification is `impact_possible` or `impact_strong`, and the session is not suppressed. Auto-created incidents still begin in `awaiting_confirmation`.

## 7. Risk (`/api/risk`)

| Method | Path | Access | Description |
| --- | --- | --- | --- |
| GET | `/api/risk/segments` | User | Recomputes missing rows if needed. Returns `SegmentListOut {items, summary, generated_at, methodology, disclaimer}`. Each item is `SegmentRiskOut` with static road attributes, GeoJSON-like `geometry: [[lat, lon], ...]` and nested `risk: RiskDetailOut`. |
| GET | `/api/risk/segments/{segment_id}` | User | `SegmentRiskOut`; `404` if segment does not exist. |
| POST | `/api/risk/recompute` | Admin | Recomputes all segment risks and snapshots. Returns `SegmentListOut`; audits `risk.recompute`. |
| GET | `/api/risk/hotspots` | User | Query `days` (1-180, default 45), `eps_km` (0.05-2.0, default 0.25), `min_samples` (2-20, default 2). Returns `HotspotListOut {items, generated_at, params, disclaimer}`; DBSCAN over haversine distance on active hazards and non-rejected near-misses. |
| GET | `/api/risk/forecast` | User | Query `segment_id` (optional; omit for citywide average), `horizon_days` (1-14, default 7). Returns `ForecastOut {scope, segment_id, code, name, current_score, current_level, horizon_days, trend_per_day, trend_direction, history[], forecast[{date, predicted, lower, upper}], method, confidence, r2, residual_std, disclaimer}`. |
| GET | `/api/risk/methodology` | Public | Methodology identifier, score bands, factor weights and disclaimer. |

`RiskDetailOut`: `{score, level, confidence, heuristic_score, ml_prior, previous_score, trend, factors[], ml_details, evidence, summary, methodology, model_version, computed_at, disclaimer}`. `factors[]` entries: `{key, label, raw_value, normalized, weight, points, evidence_count, explanation}`. See [RISK_SCORING.md](RISK_SCORING.md).

## 8. Incidents and simulated rescue (`/api/incidents`)

| Method | Path | Access | Description |
| --- | --- | --- | --- |
| POST | `/api/incidents` | User | Manually report a suspected incident. Body `IncidentCreateIn`: `description`, `location_text`, optional `latitude`/`longitude`/`accuracy_m`/`mode`/`priority`/`sensor_event_id`, `confirmation_timeout_s` (default 60, bounded). Creates status `awaiting_confirmation`; returns `IncidentOut`. |
| GET | `/api/incidents` | User | Query `mine` (default `true`), `status`, `priority` (`P1`-`P4`), `limit`, `offset`. Returns `IncidentListOut {items, total, scope}`; regular users always see only their own; admins can set `mine=false`. |
| GET | `/api/incidents/map` | User | Query `mine` (default `true`), `days` (1-365, default 30). Returns `IncidentMapOut {items[{public_id, status, priority, lat, lon, created_at, note}], total, disclaimer}`. |
| GET | `/api/incidents/{public_id}` | User | `IncidentOut` with `events[]` timeline and `assignments[]`. Owner or admin. |
| POST | `/api/incidents/{public_id}/confirm` | User | Optional `IncidentNoteIn {note}`. Allowed from `awaiting_confirmation` -> `confirmed`. |
| POST | `/api/incidents/{public_id}/cancel` | User | Optional `{note}`. Allowed from `awaiting_confirmation` or `confirmed` -> `cancelled_false_alarm`; sets `false_alarm=true`, marks the linked sensor event `safe_false_alarm` and sets session suppression. |
| POST | `/api/incidents/{public_id}/escalate` | User | Body `EscalateIn {reason: "operator"|"confirmation_timeout", note?}`. From `confirmed` with `operator`; or from `awaiting_confirmation` with `confirmation_timeout` only when the deadline has passed and suspicion >= 0.85. Creates simulated assignments/contact notifications and sets `escalated_simulated`. |
| POST | `/api/incidents/{public_id}/resolve` | User | Optional `{note}`. Allowed from `confirmed` or `escalated_simulated` -> `resolved`; completes assignments. |
| POST | `/api/incidents/{public_id}/assignments/{assignment_id}/advance` | User | Body `AssignmentAdvanceIn {status: "accepted"|"en_route"|"on_scene"|"completed"|"unavailable", note?}`. Progress only moves forward; `unavailable` is terminal. |

Invalid workflow transitions return `409` with the allowed states in `detail`. `IncidentOut` includes `id, public_id, status, priority, suspicion_score, confidence, trigger, mode, latitude, longitude, accuracy_m, location_source, location_text, description, is_simulation, false_alarm, confirmation_required, confirmation_deadline, confirmation_overdue, confirmed_at, escalated_at, resolved_at, cancelled_at, created_at, updated_at, events[], assignments[], sensor_event_public_id`.

`AssignmentOut` includes responder name/kind/phone, `is_simulated`, `status`, `eta_minutes`, `distance_km`, `note`, timestamps. Timeline `events[]` entries: `{id, at, actor, event_type, note, meta}`.

## 9. Notifications (`/api/notifications`)

| Method | Path | Access | Description |
| --- | --- | --- | --- |
| GET | `/api/notifications` | User | Query `unread_only` (default `false`), `limit` (default 50, max 200). Returns `NotificationListOut {items, unread, total}` for the current user. |
| POST | `/api/notifications/read-all` | User | Marks all own notifications read. Returns `MessageOut {detail, ok, meta: {updated}}`. |
| POST | `/api/notifications/{notification_id}/read` | User | Marks one own notification read; returns `NotificationOut`; `404` if not owned. |

`NotificationOut`: `{id, type, title, message, severity, channel, status, incident_id, created_at, read_at}`.

## 10. Analytics and exports (`/api/analytics`)

| Method | Path | Access | Description |
| --- | --- | --- | --- |
| GET | `/api/analytics/overview` | Admin | 30-day overview object: risk summary, report/hazard breakdowns, near-miss patterns, incident statuses/priorities, sensor classifications, moderation counts and generated timestamp. |
| GET | `/api/analytics/rider` | User | Personal 30-day snapshot for the current user: own hazards, near-misses, incidents, sessions, sensor events and contacts. |
| GET | `/api/analytics/reports` | Admin | Query `days` (1-90, default 30). Hazard/near-miss aggregates by type, severity, status, pattern, context and day, plus verification metrics. |
| GET | `/api/analytics/export` | Admin | Query `dataset` (`summary`, `hazards`, `near_misses`, `incidents`, `risk`) and `format` (`json` or `csv`). Returns an attachment with `Content-Disposition` filename. |

## 11. Admin and ML operations (`/api/admin`)

| Method | Path | Access | Description |
| --- | --- | --- | --- |
| GET | `/api/admin/users` | Admin | Query `search` (matches email/name), `role` (`user`/`admin`), `limit` (1-500, default 100), `offset`. Returns `AdminUserListOut {items: UserOut[], total}`. |
| PATCH | `/api/admin/users/{user_id}` | Admin | `AdminUserUpdateIn {role?, is_active?}`. Returns `UserOut`. `400` when demoting/deactivating self or removing the last active admin; audited. |
| GET | `/api/admin/audit` | Admin | Query `action`, `search`, `limit` (1-500, default 100), `offset`. Returns `AuditListOut {items: AuditLogOut[], total}` newest first. |
| GET | `/api/admin/ml` | Admin | `{artifacts_present, registry, methodology_doc, ...}` including metrics, algorithms, features, coefficients (risk), disclaimers and library versions. |
| POST | `/api/admin/ml/retrain` | Admin | Retrains all four models synchronously on synthetic data, clears caches, recomputes all segment risks, writes an audit entry and returns `{retrain: {metrics, seconds, registry_path}, recomputed_segments, registry, notice}`. |
| GET | `/api/admin/system` | Admin | Application version, database dialect/location summary, table row counts, model availability, seed/demo info, environment flags and simulation notice. |

## 12. Demo workspace (`/api/demo`)

| Method | Path | Access | Description |
| --- | --- | --- | --- |
| GET | `/api/demo/scenarios` | User | List of the four `DemoScenarioInfo {id, layer, title, description, steps[]}`. |
| GET | `/api/demo/accounts` | Public | `{accounts: [{email, password, name, role, label}], notice}` for the seeded demo personas. |
| GET | `/api/demo/window-template/{kind}` | User | `kind` in `normal`, `pothole_jolt`, `hard_braking`, `harsh_cornering`, `unusual_motion`, `crash_impact`, `device_drop`; query `seed` (0-100000, default 42). Returns synthetic template with top-level `kind, mode, samples[100] (t_ms, ax, ay, az, gx, gy, gz), speed_kmh, prev_speed_kmh, post_immobility_s, expected_drop_kmh, seed, note, disclaimer`. Unknown kind -> `422`. |
| POST | `/api/demo/run/{scenario_id}` | User | Runs `s1-rising-risk`, `s2-unusual-motion`, `s3-school-zone-hotspot` or `s4-crash-workflow` against real database state for the current user. Returns `DemoRunOut {scenario_id, title, summary, steps[], data}`. Unknown id -> `404`. |
| POST | `/api/demo/reset` | Admin | Deletes all demo rows and re-seeds the baseline workspace. Returns `MessageOut {detail, ok, meta: {counts, ...}}`; audited as `demo.reset`. |

### Scenario data returned in `data`

| Scenario | Key outputs |
| --- | --- |
| `s1-rising-risk` | `segment` (code/name/id), `before` and `after` scores/levels/trends, `delta`, added hazard/near-miss public ids. |
| `s2-unusual-motion` | Synthetic window header, `event` (classification, suspicion, anomaly score, reasons), `alert`, `needs_confirmation`, no new incident. |
| `s3-school-zone-hotspot` | `segment`, risk before/after, hotspot report count before/after, clusters and added reports. |
| `s4-crash-workflow` | `incident` (public id, status `awaiting_confirmation`, priority, suspicion), `event`, `alert` and next steps. |

## 13. End-to-end rescue example

```bash
# 1. Rider logs in
curl -s -X POST http://127.0.0.1:8000/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"email":"rider@roadguard.ai","password":"Rider@2026"}'

# 2. Run the crash-like scenario (use the access_token from step 1)
curl -s -X POST http://127.0.0.1:8000/api/demo/run/s4-crash-workflow \
  -H "Authorization: Bearer $TOKEN"

# 3. Confirm the returned incident, then start simulated dispatch
curl -s -X POST http://127.0.0.1:8000/api/incidents/$INCIDENT_ID/confirm \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"note":"Rider confirmed"}'
curl -s -X POST http://127.0.0.1:8000/api/incidents/$INCIDENT_ID/escalate \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"reason":"operator"}'

# 4. Advance a simulated responder using an assignment id from the response
curl -s -X POST http://127.0.0.1:8000/api/incidents/$INCIDENT_ID/assignments/$ASSIGNMENT_ID/advance \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"status":"en_route"}'

# 5. Resolve
curl -s -X POST http://127.0.0.1:8000/api/incidents/$INCIDENT_ID/resolve \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"note":"Simulated exercise complete"}'
```

Remember: no real emergency service is contacted at any step. In a real emergency, call `112`.
