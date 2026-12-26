"""Feature extraction for raw smartphone sensor windows.

Input samples use SI units:
- accelerometer ax/ay/az in m/s^2 (including gravity, as reported by browsers)
- gyroscope gx/gy/gz in deg/s
- t_ms is milliseconds from the start of the window
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

G = 9.80665


def _round(value: float, digits: int = 4) -> float:
    return round(float(value), digits)


def extract_window_features(
    samples: list[dict[str, Any]],
    *,
    speed_kmh: float | None = None,
    prev_speed_kmh: float | None = None,
    post_immobility_s: float | None = None,
    gps_available: bool = True,
) -> dict[str, Any]:
    if len(samples) < 8:
        raise ValueError("At least 8 samples are required to analyse a sensor window")

    ordered = sorted(samples, key=lambda s: s["t_ms"])
    t_s = np.array([s["t_ms"] for s in ordered], dtype=float) / 1000.0
    acc = np.array([[s["ax"], s["ay"], s["az"]] for s in ordered], dtype=float)
    gyro = np.array([[s.get("gx", 0.0), s.get("gy", 0.0), s.get("gz", 0.0)] for s in ordered], dtype=float)

    duration_s = max(float(t_s[-1] - t_s[0]), 1e-3)
    median_dt = float(np.median(np.diff(t_s))) if len(t_s) > 1 else 0.02
    median_dt = max(median_dt, 1e-3)

    total_g = np.linalg.norm(acc, axis=1) / G
    median_mag = float(np.median(total_g))
    dev = total_g - median_mag
    abs_dev = np.abs(dev)

    peak_accel_g = float(np.max(total_g))
    peak_dynamic_g = float(np.max(abs_dev))
    p95_g = float(np.percentile(total_g, 95))
    rms_dynamic_g = float(np.sqrt(np.mean(dev**2)))

    # jerk on total acceleration magnitude (g/s)
    dt = np.diff(t_s)
    dt = np.where(dt <= 0, median_dt, dt)
    diffs = np.diff(total_g) / dt
    jerk_peak_g_s = float(np.max(np.abs(diffs))) if len(diffs) else 0.0
    jerk_rms_g_s = float(np.sqrt(np.mean(diffs**2))) if len(diffs) else 0.0

    gyro_mag = np.linalg.norm(gyro, axis=1)
    gyro_peak_dps = float(np.max(gyro_mag))
    gyro_rms_dps = float(np.sqrt(np.mean(gyro_mag**2)))
    gyro_p95_dps = float(np.percentile(gyro_mag, 95))

    # count distinct acceleration spikes (bursts) above 2.2 g
    spike_threshold = max(2.2, median_mag + 1.1)
    above = total_g > spike_threshold
    spike_count = 0
    in_burst = False
    last_spike_t = -1.0
    for i, flag in enumerate(above):
        if flag:
            if not in_burst and (t_s[i] - last_spike_t) > 0.12:
                spike_count += 1
            in_burst = True
            last_spike_t = float(t_s[i])
        else:
            in_burst = False

    # orientation shift: angle between mean acceleration vector at start and end
    tail = max(3, len(ordered) // 5)
    v_start = acc[:tail].mean(axis=0)
    v_end = acc[-tail:].mean(axis=0)
    n1, n2 = np.linalg.norm(v_start), np.linalg.norm(v_end)
    if n1 > 1e-6 and n2 > 1e-6:
        cosang = float(np.clip(np.dot(v_start, v_end) / (n1 * n2), -1.0, 1.0))
        tilt_change_deg = float(np.degrees(np.arccos(cosang)))
    else:
        tilt_change_deg = 0.0

    min_total_g = float(np.min(total_g))
    free_fall_present = bool(min_total_g < 0.35)

    if prev_speed_kmh is not None and speed_kmh is not None:
        speed_drop_kmh = max(0.0, float(prev_speed_kmh) - float(speed_kmh))
        speed_reported = True
    else:
        speed_drop_kmh = 0.0
        speed_reported = False

    return {
        "peak_accel_g": _round(peak_accel_g),
        "peak_dynamic_g": _round(peak_dynamic_g),
        "accel_p95_g": _round(p95_g),
        "accel_rms_dynamic_g": _round(rms_dynamic_g),
        "jerk_peak_g_s": _round(jerk_peak_g_s, 3),
        "jerk_rms_g_s": _round(jerk_rms_g_s, 3),
        "gyro_peak_dps": _round(gyro_peak_dps, 2),
        "gyro_rms_dps": _round(gyro_rms_dps, 2),
        "gyro_p95_dps": _round(gyro_p95_dps, 2),
        "tilt_change_deg": _round(tilt_change_deg, 2),
        "accel_spike_count": int(spike_count),
        "min_accel_g": _round(min_total_g),
        "free_fall_present": free_fall_present,
        "speed_drop_kmh": _round(speed_drop_kmh, 2),
        "speed_reported": speed_reported,
        "post_immobility_s": _round(post_immobility_s or 0.0, 2),
        "gps_lost": not gps_available,
        "sample_count": len(ordered),
        "duration_ms": int(round(duration_s * 1000)),
        "sample_rate_hz": _round(1.0 / median_dt, 1),
    }


def safe_float(value: Any, default: float = 0.0) -> float:
    try:
        out = float(value)
        if math.isnan(out) or math.isinf(out):
            return default
        return out
    except (TypeError, ValueError):
        return default
