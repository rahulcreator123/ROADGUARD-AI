# Risk Scoring Methodology

ROADGUARD AI's PREVENT layer assigns each road segment a transparent composite risk index from **0 to 100**. The index is **not a crash probability** and must not be used for enforcement or life-safety decisions. It is designed to answer "where is risk pressure building, and which signals explain it?" using recent, locally generated data.

Implementation: `backend/app/ml/risk_model.py` (heuristic + ML prior) and `backend/app/services/risk_service.py` (feature aggregation, recompute, snapshots, hotspots, forecasts).

## 1. Formula

```text
score = round(clamp(0.80 * heuristic_score + 0.20 * ml_prior, 0, 100), 1)

heuristic_score = sum over 7 factors of: weight_i * (1 - exp(-raw_i / k_i)) * 100
ml_prior        = 100 * P(elevated_risk_tier | 10 features)   [logistic model, synthetic-trained]
```

- The **80%** heuristic part is fully transparent and stable.
- The **20%** ML pattern prior captures combinations of features learned from synthetic data; its contribution and top logit contributions are shown in the UI.
- `heuristic_score` is 0 whenever there are no signals and static quality is perfect; each factor saturates toward its weight as raw pressure grows.

## 2. The seven heuristic factors

| Key | Label | Raw input (weight in evidence) | k (saturation) | Weight |
| --- | --- | --- | --- | --- |
| `hazard_activity` | Hazard activity | `hazard_pressure` | 6.0 | 0.17 |
| `near_miss_activity` | Near-miss activity | `near_miss_pressure` | 5.5 | 0.18 |
| `speed_risk` | Speed risk | `speed_pressure` | 4.5 | 0.14 |
| `incident_history` | Incident history | `incident_pressure` | 4.0 | 0.14 |
| `road_surface` | Road surface condition | `surface_pressure` | 5.0 | 0.16 |
| `visibility` | Visibility & lighting | `visibility_pressure` | 3.5 | 0.13 |
| `exposure` | Exposure & speed limit | `0.45 * exposure + 0.55 * speed_limit_norm` (linear, no saturation) | n/a | 0.08 |
| | | | **Total** | **1.00** |

Each factor response includes `raw_value`, `normalized` (0-100), `weight`, `points = weight * normalized`, `evidence_count` and an `explanation`. Factors are sorted by points in the summary text, while the API returns all seven in a fixed order.

## 3. Feature aggregation (`risk_service.py`)

Only recent data is included, with exponential time decay `exp(-age_days / scale_days)`:

| Signal | Window | Inclusion | Weighting |
| --- | --- | --- | --- |
| Hazard reports | 30 days | status `reported` or `verified` | severity low 0.5 / medium 1.0 / high 1.8 x decay(21 d) x (1 + 0.2 * min(corroboration_count, 3)) |
| Near-miss reports | 30 days | status != `rejected` | severity low 0.6 / medium 1.2 / high 2.0 x decay(21 d) |
| Incidents | 90 days | status != `cancelled_false_alarm` | status weight: awaiting 1.0, confirmed 1.6, escalated_simulated 2.0, resolved 1.6 x decay(45 d) |
| Speed sensor events | 30 days | `speed_kmh > speed_limit_kmh + 10` | 0.6 x decay(14 d) per event |

Derived pressures:

- `hazard_pressure = sum(weighted hazards)`
- `near_miss_pressure = sum(weighted near-misses)`
- `speed_pressure = 1.2 * (weighted `speed_risk` hazard reports) + (weighted speed sensor events)`
- `visibility_pressure = (weighted `streetlight` hazards) + 2.0 * (1 - lighting_quality)`
- `surface_pressure = (weighted pothole/damaged_road/waterlogging hazards) + 2.0 * (1 - surface_quality)`
- `incident_pressure = min(sum(weighted incidents), 8.0)`

Static road attributes:

- `exposure` by road type: highway 1.0, urban_arterial 0.85, junction 0.82, market_street 0.78, school_zone 0.72, rural 0.62 (fallback 0.75).
- `speed_limit_norm = min(speed_limit_kmh, 100) / 100`.
- `surface_quality` and `lighting_quality` are 0-1 segment properties; lower quality adds pressure.
- Evidence metadata stores `active_signals`, `categories_present`, `recency_index` (max decay across signals with 7 d decay; 14 d for incidents), per-category counts and window definitions.

## 4. ML pattern prior features

The logistic model uses 10 features: the six pressure features above, `speed_limit_norm`, `surface_quality`, `lighting_quality` and `exposure`. It is trained on 6,000 synthetic samples (4,800 train / 1,200 test, seed 42) to predict a synthetic `elevated_risk_tier` label.

| Metric | Value |
| --- | --- |
| Accuracy | 0.7458 |
| Precision | 0.7669 |
| Recall | 0.8315 |
| F1 | 0.7979 |
| ROC-AUC | 0.8161 |
| Log loss | 0.5102 |

API `ml_details` exposes the probability, logit, intercept and the top six features by `|coefficient x standardized value|`, each labelled `increases` or `decreases`. Coefficients reflect synthetic correlations, not causation.

## 5. Score bands, trend and confidence

| Level | Score range |
| --- | --- |
| `low` | 0 <= score < 25 |
| `moderate` | 25 <= score < 50 |
| `high` | 50 <= score < 75 |
| `critical` | 75 <= score <= 100 |

For the citywide summary, the average score is labelled with the same bands.

**Trend** compares the new score with the stored `previous_score`:

- `rising` if delta > 1.5 points
- `falling` if delta < -1.5 points
- `stable` otherwise (including the first computation)

**Confidence** (0.20-0.95) estimates evidence strength, not accuracy:

```text
agreement = 1 - min(1, |heuristic_score - ml_prior| / 40)
confidence = 0.22
           + 0.14 * min(1, active_signals / 3)
           + 0.14 * min(1, active_signals / 10)
           + 0.16 * min(1, categories_present / 5)
           + 0.14 * clamp(recency_index, 0, 1)
           + 0.10 * agreement
if active_signals == 0: confidence = min(confidence, 0.30)
confidence = clamp(confidence, 0.20, 0.95)
```

So a segment with many recent signals across several categories and agreement between heuristic and prior gets higher confidence; an empty segment is capped at 0.30.

## 6. Recompute triggers

A segment's score is recomputed and its daily snapshot upserted when:

- a hazard report is created on that segment (response includes `risk_delta` and updated `segment_risk`);
- a near-miss report is created on that segment;
- an incident is created, confirmed, cancelled, escalated or resolved on that segment;
- a sensor window assigned to the segment is ingested;
- a hazard or near-miss is moderated (status changed) by an admin;
- an admin calls `POST /api/risk/recompute` or retrains models (`POST /api/admin/ml/retrain`);
- demo scenarios that add reports or trigger incidents run;
- `GET /api/risk/segments` finds missing rows (`ensure_risk_rows`).

`risk_scores` stores one current row per segment; `risk_snapshots` keeps one value per segment per calendar day (UTC), upserted on each recompute.

## 7. Forecasts

`GET /api/risk/forecast` uses `ml/forecasting.py`:

- Loads up to 21 daily snapshots up to today (per segment, or citywide average).
- Fits a linear trend by weighted least squares (`method: damped_weighted_linear_trend_v1`) with exponential recency weights (half-life about 8 days), so recent days matter more.
- Projects `horizon_days` (1-14 days) using a damped slope (`phi = 0.82` per day) to avoid over-extrapolating. Bands are `predicted +/- 1.645 * max(sigma, 1.5) * sqrt(1 + 0.35 * h)` (approx. 90%, widening with horizon), clamped to 0-100. Here `sigma` is the weighted residual standard deviation.
- If there are fewer than 4 snapshots, it returns a naive hold at the last value with +/-8 bands (`method: naive_hold_insufficient_history`, confidence 0.25). With no snapshots, everything is zero (`insufficient_data`).
- Reports `trend_per_day` (slope), `trend_direction` (`rising` if slope > 0.1/day, `falling` if < -0.1/day, else `stable`), `r2`, residual std, and `confidence = clamp(0.30 + 0.025 * points + 0.25 * max(0, r2) - 0.08 * sigma / 10, 0.25, 0.90)`.
- `GET /api/risk/forecast` exposes `method`, `confidence`, `r2`, `residual_std` and a disclaimer so callers can see how strong the projection is.

Forecasts are damped linear extrapolations of a smoothed risk index; they do not predict crashes and ignore weather, events, roadworks and seasonality.

## 8. Hotspots

`GET /api/risk/hotspots` runs scikit-learn DBSCAN with haversine distance on active hazards and non-rejected near-misses within the requested window (defaults: 45 days, `eps_km=0.25`, `min_samples=2`; `radius_cap_km=1.5`). Verified reports are weighted 1.25x; severity base weights are low 0.7, medium 1.2, high 2.0.

For each cluster of at least `min_samples` points:

- Centroid is the member mean; if it is more than 0.3 km from the nearest member, it is snapped to that member. Radius is `clamp(max_distance * 1000, 30, 1500)` metres.
- `total_weight` sums member weights; `risk_score = 100 * (1 - exp(-total_weight / 4.5))` and level uses the standard risk bands.
- `confidence = clamp(0.35 + 0.07 * report_count + 0.15 * verified_share, 0.30, 0.90)`.
- Output includes hazard/near-miss counts, dominant type, type and severity breakdowns, first/last report timestamps, a label and disclaimer.
- Clusters are sorted by risk score then report count and numbered `HS-001`, `HS-002`, ... by that ranking; IDs are not stable across recomputations if ordering changes.

## 9. Worked example (illustrative)

Suppose a segment has only static attributes: surface quality 0.6, lighting quality 0.5, speed limit 60 km/h, road type `urban_arterial`:

- `exposure = 0.45 * 0.85 + 0.55 * 0.60 = 0.7125`
- `surface_pressure = 2.0 * 0.4 = 0.8` -> normalized `1 - exp(-0.8/5) = 0.148` -> 2.36 points
- `visibility_pressure = 2.0 * 0.5 = 1.0` -> normalized `1 - exp(-1.0/3.5) = 0.249` -> 3.23 points
- `exposure` points = `0.08 * 71.25 = 5.70`
- Other raw pressures are 0 -> 0 points
- `heuristic_score ≈ 11.29`; the logistic prior adds 20% of its output (e.g. ~15 -> 3) -> composite around 14 (`low`), confidence capped at 0.30 because no active signals exist.

Adding several fresh high-severity hazards, near-misses and an incident raises the pressure terms and their saturating points, moving the score through `moderate` and `high` and flipping the trend to `rising` - as demonstrated by scenario `s1-rising-risk`.

## 10. Honest interpretation

- The index is an **expert-weighted, explainable prioritization heuristic with a synthetic-data prior**, not a validated risk model.
- Weights, saturation constants, decay scales and thresholds were chosen by the team for sensible demo behaviour and explainability; they are not estimated from crash outcomes.
- Community reports can be biased by reporting density, population and connectivity; low-report areas may be under-scored.
- Always show disclaimers alongside scores; never use this index for enforcement, insurance or life-safety decisions.
