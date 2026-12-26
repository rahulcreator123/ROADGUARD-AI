# AI Methodology

ROADGUARD AI uses four small, interpretable or well-understood models plus deterministic rules. Every model is trained and evaluated on **generated synthetic data** with fixed seeds. Nothing in this repository has been trained on, or validated against, real crash, near-miss, road-authority or smartphone-sensor data. Metrics are synthetic hold-out metrics for demonstrating the pipeline and must not be quoted as real-world performance.

Current registry provenance (`backend/app/ml/artifacts/model_registry.json`):

| Field | Value |
| --- | --- |
| Dataset type | `synthetic_demo` |
| Generator | `app/ml/synthetic.py` + model-specific tabular generators (fixed seeds) |
| Training seed | 42 for every model |
| Last generated (shipped artifacts) | 2026-12-26, training time ~15-20 s |
| Registry library versions | Python 3.14, NumPy 2.5.5, scikit-learn 1.10.0, joblib 1.6.0 |
| Methodology identifier | `hybrid-explainable-v1` (risk), `risk-logreg-v1.0`, `near-miss-rf-v1.0`, `motion-iforest-v1.0`, `suspicion-logreg-v1.0` |

Retraining in a different Python/scikit-learn/NumPy/joblib environment is supported and automatic; the registry records the runtime versions used. Minor metric differences (most notably in the Random Forest classifier) are expected across library versions.

## 1. Why synthetic data

- **Ethics and privacy:** real crash records, rider trajectories and sensor traces are sensitive and often unavailable to student/hackathon teams. Synthetic data avoids using anyone's data without consent.
- **Reproducibility:** fixed seeds and on-demand generation make the training pipeline deterministic and fast enough to run during setup.
- **Clear boundaries:** using synthetic data makes it impossible to confuse the prototype with a validated safety product. Every response, page and document repeats that risk scores are not crash probabilities and suspicion is not proof of a crash.

The trade-off is that synthetic patterns are cleaner and simpler than reality. Metrics below describe how well each model learns the generator, not how well it would perform on roads.

## 2. Risk pattern prior (`risk_model.py`)

**Role:** a secondary learned prior blended at 20% into the transparent 80% heuristic risk index. See [RISK_SCORING.md](RISK_SCORING.md) for the full formula.

| Item | Value |
| --- | --- |
| Version | `risk-logreg-v1.0` |
| Algorithm | `StandardScaler` + `LogisticRegression` |
| Task | Binary classification of an `elevated_risk_tier` label generated from a noisy probabilistic ground-truth function |
| Samples | 6,000 total; 4,800 train / 1,200 test (seed 42) |
| Features (10) | `hazard_pressure`, `near_miss_pressure`, `speed_pressure`, `visibility_pressure`, `surface_pressure`, `incident_pressure`, `speed_limit_norm`, `surface_quality`, `lighting_quality`, `exposure` |
| Output | Probability converted to 0-100 `ml_prior`; per-feature logit contributions (`coefficient x standardized value`) for the top six features |

| Metric | Value |
| --- | --- |
| Accuracy | 0.7458 |
| Precision | 0.7669 |
| Recall | 0.8315 |
| F1 | 0.7979 |
| ROC-AUC | 0.8161 |
| Log loss | 0.5102 |
| Positive rate (test) | 0.6033 |

**Interpretation:** the prior is accurate enough to nudge scores, but its 20% weight means the expert heuristic dominates and the result remains explainable through seven factor scores. Logistic coefficients capture linear contributions, not causality.

## 3. Near-miss conflict classifier (`near_miss_model.py`)

**Role:** maps a rider's structured near-miss report to one of five conflict patterns and exposes class probabilities and key factors.

| Item | Value |
| --- | --- |
| Version | `near-miss-rf-v1.0` |
| Algorithm | `RandomForestClassifier`, 180 trees, max depth 10 |
| Task | 5-class classification |
| Classes | `pedestrian_conflict`, `junction_conflict`, `speeding_conflict`, `rural_curve_conflict`, `mixed_traffic_conflict` |
| Samples | 6,000 total; 4,800 train / 1,200 test (seed 42) |
| Labels | Synthetic rule-like probabilities plus sampling noise |
| Inputs | 24 encoded features: one-hot context (7), involved party (6), lighting (4), normalized perceived speed, cyclical hour (`sin`, `cos`), `is_night`, `speed_over_45`, `two_wheeler_involved`, `pedestrian_involved` |

| Metric | Value |
| --- | --- |
| Accuracy | 0.6567 |
| Macro F1 | 0.5731 |
| Weighted F1 | 0.6326 |

| Class | Precision | Recall | F1 | Support |
| --- | --- | --- | --- | --- |
| `pedestrian_conflict` | 0.625 | 0.838 | 0.716 | 376 |
| `junction_conflict` | 0.772 | 0.670 | 0.717 | 288 |
| `speeding_conflict` | 0.462 | 0.097 | 0.160 | 124 |
| `rural_curve_conflict` | 0.607 | 0.759 | 0.675 | 224 |
| `mixed_traffic_conflict` | 0.700 | 0.521 | 0.598 | 188 |

**Interpretation:** the classifier is moderately useful for pedestrian, junction and rural-curve patterns and weak for speeding conflicts (very low recall). It is presented as a supporting signal in the near-miss journal, not an authoritative cause. Per-report `key_factors` list the most influential encoded inputs.

## 4. Motion anomaly detector (`motion_model.py`)

**Role:** unsupervised anomaly score for a sensor window, independent of the suspiciousness classifier, contributing to fusion and explanations.

| Item | Value |
| --- | --- |
| Version | `motion-iforest-v1.0` |
| Algorithm | `IsolationForest`, 200 trees, `contamination=0.08` |
| Training data | 2,400 synthetic **normal riding** windows only (seed 42) |
| Features (9) | `peak_accel_g`, `peak_dynamic_g`, `accel_rms_dynamic_g`, `jerk_peak_g_s`, `gyro_peak_dps`, `gyro_rms_dps`, `tilt_change_deg`, `accel_spike_count`, `free_fall_present` |
| Score mapping | Raw Isolation Forest score rescaled to 0-100 using training-normal median and 99.5th percentile (`raw_p995`) |
| Flag threshold | 55.0 (fixed from normal training distribution) |
| Evaluation set | 400 synthetic normal windows + 420 synthetic anomaly windows |

| Metric | Value |
| --- | --- |
| Normal flag rate (false-positive proxy) | 0.045 |
| Overall anomaly recall | 0.9976 |
| Precision | 0.9588 |
| F1 | 0.9778 |
| Mean score, normal windows | 13.16 |
| Mean score by anomaly kind | pothole jolt 120.0, hard braking 116.3, harsh cornering 119.7, unusual motion 120.0, crash impact 120.0, device drop 120.0 |
| Recall by kind | pothole 1.0, hard braking 0.986, harsh cornering 1.0, unusual motion 1.0, crash impact 1.0, device drop 1.0 |

**Interpretation:** synthetic anomalies are deliberately distinct from normal riding, so scores saturate and recall is near ceiling. This will not hold on real phones. The anomaly score is therefore blended with rules and a supervised suspicion model, and caps prevent devices drops and potholes from escalating.

## 5. Accident suspicion model (`suspicion_model.py`)

**Role:** combine motion features and context into a calibrated-in-spirit 0-1 suspicion probability, with deterministic false-positive caps before any incident is considered.

### Pipeline

1. **Rule classification (`rule_classify`)** from window features:
   - free-fall present, peak acceleration >= 3 g and speed drop < 8 km/h -> `device_drop`
   - peak acceleration >= 4 g -> `impact_strong` if speed drop >= 12 km/h or immobility >= 2 s or (gyro >= 180 deg/s and tilt >= 20 deg), else `impact_possible`
   - peak acceleration >= 2 g -> `pothole_jolt`
   - speed drop >= 12 km/h -> `hard_braking`
   - gyro >= 90 deg/s and tilt >= 12 deg -> `harsh_cornering`
   - otherwise `normal`
2. **Motion anomaly score** from the Isolation Forest (context for reports; always computed for the event).
3. **Logistic suspicion model** `StandardScaler + LogisticRegression` on 19 engineered features:
   `peak_accel_g`, `peak_dynamic_g`, `gyro_peak_dps`, `tilt_change_deg`, `jerk_peak_g_s`, `accel_rms_dynamic_g`, `speed_drop_kmh`, `post_immobility_s`, `free_fall_present`, `moving_context`, `gps_lost`, `isolated_spike`, `vulnerable_mode`, `night_time`, `corroboration_count`, `impact_x_immobility`, `impact_x_speed_drop`, `gyro_x_immobility`, `freefall_stationary`.
4. **Deterministic caps** applied to the model probability:
   - `device_drop` or free-fall while stationary: cap **0.12**
   - `pothole_jolt`: cap **0.12**
   - `normal`, `hard_braking`, `harsh_cornering`: cap **0.30**
   - single isolated spike in an impact-like window: cap **0.40**
5. **Thresholds and levels:**
   - Levels: `low` < 0.15, `moderate` < 0.40, `high` < 0.70, `very_high` >= 0.70.
   - `needs_confirmation`: suspicion >= **0.15** (asks the rider whether they are okay).
   - `auto_incident_eligible`: suspicion >= **0.58** **and** rule class in (`impact_possible`, `impact_strong`), and the session is not under false-alarm suppression. Creation still produces `awaiting_confirmation`, never a confirmed crash.
   - Timeout escalation (no user confirmation) is restricted to suspicion >= **0.85** after the confirmation deadline; it remains simulated.
6. **Feedback loop:** marking an event "I'm safe" or cancelling a linked incident sets a 120-second per-session suppression window during which no auto-incidents are created.

### Training and synthetic metrics

| Item | Value |
| --- | --- |
| Version | `suspicion-logreg-v1.0` |
| Dataset | 5,200 synthetic windows across 7 motion scenarios: `normal`, `pothole_jolt`, `hard_braking`, `harsh_cornering`, `unusual_motion`, `crash_impact`, `device_drop` |
| Split | 4,056 train / 1,144 test (seed 42) |
| Label | `accident_suspected` from synthetic noisy ground truth |

| Metric | Value |
| --- | --- |
| Accuracy | 0.9056 |
| Precision | 0.9806 |
| Recall | 0.6601 |
| F1 | 0.7891 |
| ROC-AUC | 0.937 |
| Brier score | 0.070 |
| Positive rate (test) | 0.2675 |

Mean suspicion vs synthetic label rate by scenario:

| Scenario | Mean suspicion | Synthetic label rate |
| --- | --- | --- |
| `normal` | 0.053 | 0.040 |
| `pothole_jolt` | 0.021 | 0.021 |
| `hard_braking` | 0.061 | 0.088 |
| `harsh_cornering` | 0.057 | 0.040 |
| `unusual_motion` | 0.351 | 0.357 |
| `crash_impact` | 0.983 | 0.990 |
| `device_drop` | 0.211 | 0.129 |

**Interpretation:** the model is high-precision and deliberately conservative: it misses some synthetic positives (recall 0.66) in exchange for fewer false alarms, and deterministic caps further reduce escalation from potholes, drops and single spikes. `unusual_motion` lands in the "needs confirmation" band but is not auto-incident eligible because the rule class is not an impact class.

### Runtime safety fallbacks

- If the suspicion or motion artifact is missing, deterministic rule/heuristic fallbacks still produce a classification and score (`mode: "fallback"`), so the API does not silently crash.
- Model artifacts are cached by file modification time; retraining clears caches via `registry.clear_caches()`.
- Artifacts are automatically retrained on startup/tests when runtime library versions differ from those recorded in the registry, preventing pickle incompatibility errors.

## 6. Window features (`features.py`)

Input samples use browser-style units: acceleration `ax/ay/az` in m/s^2 including gravity, angular velocity `gx/gy/gz` in deg/s, and `t_ms`. Feature extraction:

- Total acceleration magnitude is divided by 9.80665 to obtain g; peak `peak_accel_g` is the maximum total magnitude.
- A filtered baseline magnitude is computed and subtracted to get dynamic acceleration deviation (`peak_dynamic_g`, `accel_rms_dynamic_g`, `jerk_peak_g_s` from the derivative).
- Gyroscope magnitude gives `gyro_peak_dps`, `gyro_rms_dps`, `gyro_p95_dps`.
- Orientation change (`tilt_change_deg`) is estimated by comparing early and late accelerometer direction vectors.
- Rule/context flags include `accel_spike_count`, `free_fall_present`, `isolated_spike`, `speed_drop_kmh`, `post_immobility_s`, `moving_context`, `gps_lost`, `vulnerable_mode`, `night_time`.
- Location context: when a window has no GPS fix, the session's last known location is used if available; `location_source` records `window_gps`, `last_known` or `not_available`.

## 7. Other ML and statistical components

- **Risk forecast (`forecasting.py`):** a damped, exponentially weighted linear least-squares trend (`method: damped_weighted_linear_trend_v1`) over up to 21 daily `risk_snapshots`. Older points receive exponentially lower weight (half-life about 8 days) and the recent slope is damped by `phi = 0.82` per forecast day. Bands use 1.645 x residual spread widening with horizon (approx. 90% interval) and clamp to 0-100. With fewer than 4 points it falls back to a naive hold with +/-8 bands. The 14-day maximum horizon, `r2` and `confidence` are reported; this is an extrapolation, not a causal model.
- **Hotspot clustering (`hotspots.py`):** DBSCAN using haversine distance over active hazards and non-rejected near-misses (default 45 days, `eps_km=0.25`, `min_samples=2`). Severity weights: low 0.7, medium 1.2, high 2.0; verified reports are weighted 1.25x. Cluster risk is `100 * (1 - exp(-total_weight / 4.5))`, confidence rises with report count and verified share (0.30-0.90), and clusters are ranked `HS-001`, `HS-002`, ... by risk score. The centroid is the member mean, snapped to the nearest member if it lies more than 0.3 km away; radius is capped at 1.5 km.
- **Synthetic window generator (`synthetic.py`):** produces 100-sample windows for seven scenario kinds with configurable seed, including normal riding vibration and event-specific impulse/rotation/speed patterns. It is used both for training/evaluation and for `GET /api/demo/window-template/{kind}`; outputs are labelled synthetic.

## 8. Explainability

| Model | Explanation exposed |
| --- | --- |
| Risk index | Seven factor entries with raw value, normalized value (0-100), weight, points, evidence count and text; heuristic vs ML split; logistic logit contributions and intercept; evidence counts and windows; human-readable summary |
| Near-miss classifier | Class probabilities, predicted pattern label/confidence and key encoded factors |
| Motion anomaly | Score 0-100, raw score, threshold flag and model version |
| Suspicion fusion | Rule classification; model logit contributions (top 8); supporting/mitigating/context reasons; applied deterministic caps; thresholds; confidence based on signal completeness; disclaimer |

## 9. Reproducibility

```bash
cd backend
python -m app.ml.train
```

The command retrains all four models with seed 42, rewrites the joblib bundles, updates `model_registry.json` (metrics, algorithms, features, coefficients, dataset disclaimer, library versions, generation time) and clears model caches. It takes roughly 15-30 seconds on a laptop CPU. In the app, admins can trigger the same pipeline from **Admin -> ML registry -> Retrain models** or `POST /api/admin/ml/retrain`; segment risk scores are recomputed immediately afterwards.

Because `ensure_models_trained()` checks Python major.minor and NumPy/scikit-learn/joblib versions recorded in the registry, moving the project to a different environment retrains artifacts automatically rather than failing at unpickle time.

## 10. Validation gaps and ethical position

- No real-world validation, calibration study, subgroup analysis or external test set exists.
- Near-miss classes are synthetic; real reporting behaviour (under-reporting, misremembering speed/time) is not modelled.
- Sensor windows from real phones will differ substantially in sampling rate, orientation, mounting and noise; field trials are mandatory before any safety claim.
- The system is camera-independent and does not perform identity recognition, facial analysis or driver surveillance.
- Human confirmation is always required before any dispatch; simulation labels, `112` reminders and disclaimers are part of the API contract and UI.
- Periodically re-check metrics and disclaimers when retraining; update `docs/` and `model_registry.json` together.
