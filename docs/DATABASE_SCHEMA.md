# Database Schema

ROADGUARD AI uses a single local **SQLite** database at `backend/data/roadguard.db` (overridable with `ROADGUARD_DB_URL` or by moving `ROADGUARD_DATA_DIR`). Tables are declared as SQLAlchemy 2 ORM models in `backend/app/models.py` and created with `Base.metadata.create_all()` on startup. There is no Alembic migration layer; the database is demo data and can be recreated at any time.

## Conventions

- Every table has an integer surrogate primary key `id` unless noted. Public-facing identifiers use prefixed strings: `RG-HZ-` hazards, `RG-NM-` near-misses, `RG-SE-` sensor events, `RG-INC-` incidents, `SES-` sessions.
- Timestamps are naive UTC datetimes (`utcnow()` helper).
- List/dict columns (`geometry`, `factors`, `ml_details`, `evidence`, `features`, `explanation`, `probabilities`, `state`, `meta`) are SQLAlchemy `JSON` columns stored as JSON text in SQLite.
- Deduplication uses unique nullable `client_event_id` columns on `hazard_reports`, `near_miss_reports` and `sensor_events`, supporting offline retry safety.
- The SQLite engine enables `PRAGMA foreign_keys=ON` on every connection (`backend/app/database.py`). User references on reports, incidents, events, sessions, audit logs and notifications use `ON DELETE SET NULL`; per-user settings, contacts, road risk scores/snapshots and incident timeline entries use `ON DELETE CASCADE` where declared.

## Entity map

```text
users 1---1 user_settings
users 1---* emergency_contacts
users 1---* hazard_reports / near_miss_reports / monitoring_sessions / sensor_events
users 1---* accident_incidents / notifications / audit_logs
road_segments 1---1 risk_scores
road_segments 1---* risk_snapshots (one per day), hazard_reports, near_miss_reports,
                sensor_events, accident_incidents
monitoring_sessions 1---* sensor_events, accident_incidents
sensor_events 1---0..1 accident_incidents (mutual reference with accident_incidents.sensor_event_id)
accident_incidents 1---* incident_events, incident_assignments, notifications
responders 1---* incident_assignments
```

## Tables

### Identity, consent and access

**`users`** - registered accounts and seeded demo personas.

| Column | Notes |
| --- | --- |
| `id` | PK |
| `email` | unique, indexed |
| `name` | display name |
| `password_hash` | `pbkdf2_sha256$<iterations>$<salt_hex>$<digest_hex>` |
| `role` | `user` (default) or `admin` |
| `is_active` | default true; inactive users cannot authenticate or use tokens |
| `created_at`, `last_login_at` | UTC timestamps |

**`user_settings`** - one row per user, created lazily or at seed time.

| Column | Notes |
| --- | --- |
| `id`, `user_id` | PK; `user_id` unique FK -> `users.id` |
| `share_reports_anonymously` | default true |
| `sensor_monitoring_consent` | default false; gates live sessions and live sensor windows |
| `location_permission_ack` | default false; gates coordinates in live sensor windows |
| `notify_emergency_contacts` | default true; controls simulated contact notifications on dispatch |
| `data_retention_days` | default 365; stored user preference (no automatic purge job) |
| `demo_mode` | default true |
| `updated_at` | last settings change |

**`emergency_contacts`** - rider-managed contacts (max 10 per user enforced by API).

| Column | Notes |
| --- | --- |
| `id`, `user_id` (FK, indexed) | owner |
| `name`, `phone`, `relation` | contact details; `relation` defaults to `Family` |
| `notify_on_incident` | default true; only these contacts are simulated-notified |
| `created_at` | UTC |

### Roads and PREVENT data

**`road_segments`** - 12 seeded Chennai corridors.

| Column | Notes |
| --- | --- |
| `id`, `code` (unique, indexed), `name` | e.g. `SEG-001` "GST Road (NH-45) Highway Stretch" |
| `road_type` | `highway`, `urban_arterial`, `school_zone`, `rural`, `market_street`, `junction` |
| `description`, `length_km`, `speed_limit_kmh`, `lanes` | static attributes |
| `surface_quality`, `lighting_quality` | 0-1 static quality scores used by risk features |
| `geometry` | JSON list of `[lat, lon]` points |
| `centroid_lat`, `centroid_lon`, `district`, `source` | location and provenance (`synthetic_demo`) |
| `created_at` | UTC |

**`hazard_reports`** - community road hazard reports.

| Column | Notes |
| --- | --- |
| `id`, `public_id` (unique) | identifier |
| `user_id` (FK, indexed, nullable on account deletion), `segment_id` (FK, indexed) | ownership and assigned corridor (within 0.4 km) |
| `type` (indexed) | `pothole`, `damaged_road`, `streetlight`, `obstruction`, `unsafe_crossing`, `waterlogging`, `speed_risk`, `other` |
| `severity` | `low`, `medium`, `high` |
| `description`, `latitude`, `longitude`, `accuracy_m`, `location_text` | report content |
| `status` (indexed) | `reported` (default), `verified`, `rejected`, `resolved` |
| `corroboration_count` | community corroboration counter used in risk weighting |
| `client_event_id` (unique) | idempotency key from offline queue |
| `source` | `user` or `seed` |
| `moderated_by` (FK -> `users.id`), `moderated_at` | admin moderation audit |
| `created_at` (indexed), `updated_at` | timestamps |

**`near_miss_reports`** - near-miss journal entries and classifier output.

| Column | Notes |
| --- | --- |
| `id`, `public_id` (unique) | identifier |
| `user_id` (FK, indexed, nullable on deletion), `segment_id` (FK, indexed) | ownership and corridor |
| `context` (indexed) | `pedestrian_crossing`, `junction`, `curve`, `school_zone`, `highway_merge`, `rural_road`, `market_street` |
| `involved_party` | `two_wheeler`, `pedestrian`, `cyclist`, `car`, `bus_truck`, `unknown` |
| `severity` | `low`, `medium`, `high` |
| `perceived_speed_kmh`, `hour`, `lighting` | situational inputs; `lighting` in `daylight`, `dusk`, `night`, `low_visibility` |
| `description`, `latitude`, `longitude`, `accuracy_m`, `location_text` | report content |
| `pattern` | classifier label: `pedestrian_conflict`, `junction_conflict`, `speeding_conflict`, `rural_curve_conflict`, `mixed_traffic_conflict` |
| `pattern_confidence`, `probabilities`, `key_factors` | classifier outputs/explanations |
| `status` (indexed) | `reported`, `verified`, `rejected`, `resolved` |
| `client_event_id` (unique), `source`, `moderated_by`, `moderated_at` | idempotency, provenance, moderation |
| `created_at` (indexed), `updated_at` | timestamps |

**`risk_scores`** - current computed risk per segment (one row per segment, unique FK `segment_id`).

| Column | Notes |
| --- | --- |
| `score`, `level` | composite 0-100 and `low` / `moderate` / `high` / `critical` |
| `confidence` | 0.2-0.95 evidence-agreement score |
| `heuristic_score`, `ml_prior` | components of the 80/20 blend |
| `previous_score`, `trend` | `rising` / `falling` / `stable` (threshold +/-1.5 points) |
| `factors` | JSON list of seven factor explanations with raw value, normalized value, weight and points |
| `ml_details` | JSON logistic-prior details: probability, logit, intercept and top feature contributions |
| `evidence` | JSON signal counts, categories, recency and aggregation windows |
| `summary`, `methodology`, `model_version` | human-readable explanation and version stamps |
| `computed_at` | last recompute time |

**`risk_snapshots`** - daily history for forecasts; unique constraint `(segment_id, snapshot_date)`.

| Column | Notes |
| --- | --- |
| `segment_id` (FK, indexed), `snapshot_date` (indexed) | one row per segment per day, upserted on recompute |
| `score`, `level` | snapshot values |

Seed creates 21 days of history per segment (252 rows); recompute appends/upserts today's row.

### PROTECT data

**`monitoring_sessions`** - riding sessions during which sensor windows are submitted.

| Column | Notes |
| --- | --- |
| `id`, `session_id` (unique, indexed) | `SES-XXXXXXXXXX` |
| `user_id` (FK, indexed) | owner |
| `mode` | `two_wheeler`, `pedestrian`, `bicycle`, `car` |
| `source` | `live` or `simulation` |
| `status` (indexed) | `active` or `ended` |
| `started_at`, `ended_at` | session lifetime |
| `window_count`, `anomaly_count`, `event_count` | rolling counters |
| `last_lat`, `last_lon`, `last_accuracy_m`, `last_speed_kmh`, `last_position_at` | last known location fallback when GPS drops |
| `suppression_until` | per-session false-alarm suppression deadline |
| `state` | JSON summary blob |

**`sensor_events`** - one processed sensor window.

| Column | Notes |
| --- | --- |
| `id`, `public_id` (unique) | `RG-SE-XXXX` |
| `monitoring_session_id` (FK, indexed), `user_id` (FK, indexed), `segment_id` (FK, indexed) | context |
| `client_event_id` (unique) | idempotency |
| `timestamp` (indexed), `sample_count`, `duration_ms` | window timing |
| `features` | JSON extracted features (peaks, RMS, jerk, tilt, free fall, impulses, flags) |
| `accel_peak_g`, `gyro_peak_dps` | summary peaks |
| `speed_kmh`, `prev_speed_kmh`, `speed_drop_kmh` | optional speed context |
| `latitude`, `longitude`, `gps_accuracy_m`, `gps_available`, `location_source` | location context (`window_gps`, `last_known`, `not_available`) |
| `classification` | `normal`, `pothole_jolt`, `hard_braking`, `harsh_cornering`, `device_drop`, `impact_possible`, `impact_strong` |
| `anomaly_score`, `is_anomaly` | Isolation Forest anomaly score 0-100 and flag |
| `suspicion_score`, `suspicion_level`, `needs_confirmation` | fused suspicion (0-1), level (`low`, `moderate`, `high`, `very_high`) and confirmation request flag |
| `explanation` | JSON with reasons, model contributions, applied caps, model version, thresholds, disclaimer |
| `incident_id` (FK -> `accident_incidents.id`) | linked incident, if one was created |
| `user_feedback` | `safe_false_alarm`, `dismissed` or null |
| `source` | `live` or `simulation` |
| `created_at` (indexed) | UTC |

### RESCUE data

**`accident_incidents`** - suspected/confirmed incidents and their simulated rescue workflow.

| Column | Notes |
| --- | --- |
| `id`, `public_id` (unique) | `RG-INC-XXXX` |
| `user_id` (FK, indexed, nullable), `segment_id` (FK), `monitoring_session_id` (FK), `sensor_event_id` (FK) | origin |
| `status` (indexed) | `awaiting_confirmation`, `confirmed`, `escalated_simulated`, `resolved`, `cancelled_false_alarm` |
| `priority` | `P1`-`P4` derived from suspicion |
| `suspicion_score`, `confidence` | fusion signal at creation |
| `trigger` | `manual` or `sensor_fusion` |
| `mode`, `latitude`, `longitude`, `accuracy_m`, `location_source`, `location_text`, `description` | incident context |
| `is_simulation` | true by default |
| `false_alarm` | set true on cancel/false alarm |
| `confirmation_required`, `confirmation_deadline`, `confirmed_at`, `escalated_at`, `resolved_at`, `cancelled_at` | workflow timestamps |
| `created_at` (indexed), `updated_at` | timestamps |

There is a circular reference between `accident_incidents.sensor_event_id` and `sensor_events.incident_id`; both are nullable and creation sets them in one transaction.

**`responders`** - simulated emergency units used only for the demo dispatch workflow.

| Column | Notes |
| --- | --- |
| `id`, `name`, `kind` | `ambulance`, `police`, `patrol`, `towing`, `volunteer` |
| `phone` | display text such as `108 (simulated unit A)` |
| `base_lat`, `base_lon`, `status` | base position and availability (`available`, etc.) |
| `is_simulated` | always true in seed |
| `created_at` | UTC |

**`incident_assignments`** - simulated responder assignments for an incident.

| Column | Notes |
| --- | --- |
| `id`, `incident_id` (FK, indexed), `responder_id` (FK) | keys |
| `status` | `notified`, `accepted`, `en_route`, `on_scene`, `completed`, `unavailable` (monotonic forward progress except `unavailable`) |
| `eta_minutes`, `distance_km`, `note` | simulated dispatch details |
| `assigned_at`, `updated_at` | timestamps |

**`incident_events`** - append-only timeline for each incident.

| Column | Notes |
| --- | --- |
| `id`, `incident_id` (FK, indexed) | keys |
| `at`, `actor`, `event_type`, `note` | timeline entry (e.g. `created`, `confirmed`, `escalated_simulated`, `assignment_updated`, `resolved`) |
| `meta` | JSON details such as simulation flags, reason, assignment/responder info |

**`notifications`** - in-app notifications (including simulated contact-notification records).

| Column | Notes |
| --- | --- |
| `id`, `user_id` (FK, indexed), `incident_id` (FK, nullable) | recipient and related incident |
| `type`, `title`, `message` | content |
| `severity` | `info`, `warning`, `critical`, etc. |
| `channel` | `in_app`, or simulation notes such as simulated SMS/contact |
| `status` | `unread` / `read` (default `unread`) |
| `created_at` (indexed), `read_at` | timestamps |

### Governance

**`audit_logs`** - administrative and security-relevant audit trail.

| Column | Notes |
| --- | --- |
| `id`, `user_id` (FK, indexed, nullable) | actor link; also `actor` text (email/system) preserved after account deletion |
| `action` (indexed) | e.g. `incident.escalate`, `incident.confirm`, `report.moderate`, `risk.recompute`, `admin.ml_retrain`, `admin.user_update`, `demo.reset`, `auth.delete_account` |
| `entity_type`, `entity_id`, `detail` | target and human-readable detail |
| `created_at` (indexed) | UTC |

## Status summary

| Domain | Allowed values |
| --- | --- |
| User role | `user`, `admin` |
| Hazard / near-miss status | `reported`, `verified`, `rejected`, `resolved` |
| Sensor classification | `normal`, `pothole_jolt`, `hard_braking`, `harsh_cornering`, `device_drop`, `impact_possible`, `impact_strong` |
| Suspicion level | `low` (<0.15), `moderate` (<0.40), `high` (<0.70), `very_high` (>=0.70) |
| Session status | `active`, `ended` |
| Incident status | `awaiting_confirmation`, `confirmed`, `escalated_simulated`, `resolved`, `cancelled_false_alarm` |
| Assignment status | `notified`, `accepted`, `en_route`, `on_scene`, `completed`, `unavailable` |
| Risk level | `low` (<25), `moderate` (<50), `high` (<75), `critical` (>=75) |

## Seeded baseline

On an empty database, `seed.py` builds a deterministic demo workspace. Counts after a fresh seed (also what **Reset demo data** restores):

| Table | Rows |
| --- | --- |
| `users` | 4 |
| `user_settings` | 4 |
| `emergency_contacts` | 3 (2 for Meera, 1 for Priya) |
| `road_segments` | 12 |
| `hazard_reports` | 44 |
| `near_miss_reports` | 16 |
| `risk_scores` | 12 |
| `risk_snapshots` | 252 (21 days x 12 segments) |
| `monitoring_sessions` | 3 |
| `sensor_events` | 14 |
| `accident_incidents` | 3 (`RG-INC-0001` resolved, `RG-INC-0002` cancelled false alarm, `RG-INC-0003` escalated simulated) |
| `responders` | 7 simulated units |
| `incident_assignments` | 4 |
| `incident_events` | 24 |
| `notifications` | 17 |
| `audit_logs` | 55 |

Hazard seed mix: 28 reported, 12 verified, 2 resolved, 2 rejected. Near-miss seed mix: 7 reported, 8 verified, 1 rejected. Sessions/events/snapshots depend on the current date at seed time only through snapshot dates and "days ago" offsets.

## Lifecycle and retention behaviour

- **Demo reset** (`POST /api/demo/reset`, admin): clears the circular sensor/incident references, deletes rows in dependency order (audit logs, assignments, events, notifications, snapshots, risk scores, sensor events, incidents, sessions, reports, responders, segments, contacts, settings, users) and re-seeds. Existing bearer tokens may become stale and users should sign in again.
- **Account deletion** (`DELETE /api/users/me` with password): refuses if it is the last active admin; otherwise deletes the user and relies on nullable user FKs so community reports/incidents remain without the user's identity. An audit entry is recorded with `user_id = NULL`.
- **Admin user changes** (`PATCH /api/admin/users/{id}`): cannot demote/deactivate self or remove the last active admin (see tests); changes are audited.
- **`data_retention_days`** is a user preference only; no scheduled deletion job exists in this prototype.
- **Schema evolution:** because `create_all` does not alter existing tables, delete `backend/data/roadguard.db` after pulling schema changes during development.
