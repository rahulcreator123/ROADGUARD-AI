"""PREVENT: risk trend forecasting from historical risk snapshots.

Damped weighted linear trend with widening prediction bands. This is a statistical
projection of the composite risk INDEX under current conditions — not a count of
future crashes.
"""
from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import numpy as np

from ..utils import clamp

FORECAST_DISCLAIMER = (
    "Statistical projection of the composite risk index under current conditions with widening uncertainty bands. "
    "Not a prediction of crash counts and not validated for safety-critical planning."
)


def forecast_series(
    dates: list[date],
    scores: list[float],
    *,
    horizon_days: int = 7,
) -> dict[str, Any]:
    horizon_days = max(1, min(int(horizon_days), 14))
    pairs = sorted(zip(dates, scores), key=lambda p: p[0])
    if not pairs:
        today = date.today()
        return {
            "history": [],
            "forecast": [
                {
                    "date": (today + timedelta(days=h)).isoformat(),
                    "predicted": 0.0,
                    "lower": 0.0,
                    "upper": 0.0,
                }
                for h in range(1, horizon_days + 1)
            ],
            "method": "insufficient_data",
            "trend_per_day": 0.0,
            "confidence": 0.0,
            "r2": None,
            "residual_std": None,
        }

    # use the most recent 21 points
    pairs = pairs[-21:]
    history = [{"date": d.isoformat(), "score": round(float(s), 2)} for d, s in pairs]
    last_date = pairs[-1][0]

    if len(pairs) < 4:
        last = float(pairs[-1][1])
        forecast = []
        for h in range(1, horizon_days + 1):
            forecast.append(
                {
                    "date": (last_date + timedelta(days=h)).isoformat(),
                    "predicted": round(last, 1),
                    "lower": round(clamp(last - 8.0, 0.0, 100.0), 1),
                    "upper": round(clamp(last + 8.0, 0.0, 100.0), 1),
                }
            )
        return {
            "history": history,
            "forecast": forecast,
            "method": "naive_hold_insufficient_history",
            "trend_per_day": 0.0,
            "confidence": 0.25,
            "r2": None,
            "residual_std": None,
        }

    y = np.array([float(s) for _, s in pairs], dtype=float)
    x = np.arange(len(y), dtype=float)
    # exponential recency weights (half-life ~ 8 days)
    w = np.exp((x - (len(y) - 1)) / 8.0)
    W = np.sqrt(w)
    A = np.vstack([np.ones_like(x), x]).T
    coef, *_ = np.linalg.lstsq(A * W[:, None], y * W, rcond=None)
    intercept, slope = float(coef[0]), float(coef[1])
    fit = intercept + slope * x
    resid = y - fit
    weighted_mean = float(np.average(y, weights=w))
    ss_tot = float(np.sum(w * (y - weighted_mean) ** 2))
    ss_res = float(np.sum(w * resid**2))
    r2 = 1.0 - ss_res / ss_tot if ss_tot > 1e-9 else 0.0
    sigma = float(np.sqrt(ss_res / max(float(np.sum(w)), 1e-9)))

    phi = 0.82  # trend damping: the recent slope is not extrapolated at full strength
    level = intercept + slope * (len(y) - 1)
    forecast = []
    cumulative = 0.0
    for h in range(1, horizon_days + 1):
        cumulative += phi**h
        predicted = level + slope * cumulative
        half_width = 1.645 * max(sigma, 1.5) * float(np.sqrt(1.0 + 0.35 * h))
        forecast.append(
            {
                "date": (last_date + timedelta(days=h)).isoformat(),
                "predicted": round(float(clamp(predicted, 0.0, 100.0)), 1),
                "lower": round(float(clamp(predicted - half_width, 0.0, 100.0)), 1),
                "upper": round(float(clamp(predicted + half_width, 0.0, 100.0)), 1),
            }
        )

    confidence = clamp(
        0.30 + 0.025 * min(len(y), 20) + 0.25 * max(0.0, r2) - 0.08 * (sigma / 10.0),
        0.25,
        0.90,
    )
    return {
        "history": history,
        "forecast": forecast,
        "method": "damped_weighted_linear_trend_v1",
        "trend_per_day": round(slope, 3),
        "confidence": round(float(confidence), 2),
        "r2": round(float(r2), 3),
        "residual_std": round(sigma, 2),
    }
