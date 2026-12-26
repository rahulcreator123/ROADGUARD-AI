"""Synthetic smartphone sensor-window generator.

Used for (a) training the synthetic demonstration models, (b) automated tests
and (c) reproducible demo scenarios. These are SIMULATED signals, not recordings
from real devices or real crashes.
"""
from __future__ import annotations

from typing import Any

import numpy as np

FS_HZ = 50
DT = 1.0 / FS_HZ
N_SAMPLES = 100  # 2.0 second windows
G = 9.80665

WINDOW_KINDS = (
    "normal",
    "pothole_jolt",
    "hard_braking",
    "harsh_cornering",
    "unusual_motion",
    "crash_impact",
    "device_drop",
)


def _rotate_yz(acc: np.ndarray, base_ori: np.ndarray, t: np.ndarray, t0: float, deg: float, ramp_s: float = 0.2) -> np.ndarray:
    """Apply a persistent gravity-direction rotation starting at t0 (ramped)."""
    s = np.clip((t - t0) / max(ramp_s, 1e-3), 0.0, 1.0)
    theta = np.radians(deg) * s
    out = acc.copy()
    ori_rot = np.zeros_like(acc)
    ori_rot[:, 1] = base_ori[1] * np.cos(theta) - base_ori[2] * np.sin(theta)
    ori_rot[:, 2] = base_ori[1] * np.sin(theta) + base_ori[2] * np.cos(theta)
    ori_rot[:, 1] -= base_ori[1]
    ori_rot[:, 2] -= base_ori[2]
    out += ori_rot
    return out


def _base(rng: np.random.Generator, vibration: float = 1.0):
    t = np.arange(N_SAMPLES) * DT
    ori = np.array([0.25, 0.35, 9.72]) + rng.normal(0, 0.08, 3)
    ori = ori / np.linalg.norm(ori) * G
    acc = np.tile(ori, (N_SAMPLES, 1))
    acc += rng.normal(0, 0.16 * vibration, (N_SAMPLES, 3))
    buzz = 0.22 * vibration * np.sin(2 * np.pi * 4.3 * t + rng.uniform(0, 6.28)) + 0.12 * vibration * np.sin(
        2 * np.pi * 9.7 * t + rng.uniform(0, 6.28)
    )
    acc[:, 2] += buzz
    gyro = rng.normal(0, 5.5, (N_SAMPLES, 3))
    gyro[:, 2] += 10.0 * np.sin(2 * np.pi * 0.35 * t + rng.uniform(0, 6.28))
    gyro[:, 1] += 4.0 * np.sin(2 * np.pi * 0.2 * t + rng.uniform(0, 6.28))
    return t, acc, gyro, ori


def _damped_ring(t: np.ndarray, t0: float, amp: float, decay: float, freq: float) -> np.ndarray:
    dt = t - t0
    ring = amp * np.exp(-np.clip(dt, 0, None) / decay) * np.sin(2 * np.pi * freq * dt)
    return np.where(dt >= 0, ring, 0.0)


def _gauss_pulse(t: np.ndarray, t0: float, amp: float, sigma: float) -> np.ndarray:
    return amp * np.exp(-(((t - t0) / sigma) ** 2))


def _samples_payload(t: np.ndarray, acc: np.ndarray, gyro: np.ndarray) -> list[dict[str, float]]:
    out: list[dict[str, float]] = []
    for i in range(len(t)):
        out.append(
            {
                "t_ms": int(round(t[i] * 1000)),
                "ax": round(float(acc[i, 0]), 3),
                "ay": round(float(acc[i, 1]), 3),
                "az": round(float(acc[i, 2]), 3),
                "gx": round(float(gyro[i, 0]), 2),
                "gy": round(float(gyro[i, 1]), 2),
                "gz": round(float(gyro[i, 2]), 2),
            }
        )
    return out


def generate_window(
    kind: str = "normal",
    seed: int | None = None,
    speed_kmh: float | None = None,
) -> dict[str, Any]:
    """Return a synthetic sensor window payload (samples + telemetry context)."""
    if kind not in WINDOW_KINDS:
        raise ValueError(f"Unknown window kind: {kind}")
    rng = np.random.default_rng(seed)

    mode = "two_wheeler"
    vibration = float(rng.uniform(0.9, 1.3))
    base_speed = float(speed_kmh if speed_kmh is not None else rng.uniform(32, 52))
    post_immobility: float | None = None
    t, acc, gyro, ori = _base(rng, vibration)
    prev_speed = base_speed
    speed_end = max(0.0, base_speed + float(rng.normal(0, 0.8)))

    if kind == "normal":
        pass

    elif kind == "pothole_jolt":
        t0 = float(rng.uniform(0.55, 1.25))
        amp = float(rng.uniform(13.0, 17.0))
        pulse = _gauss_pulse(t, t0, amp, 0.016)
        acc[:, 2] += pulse + 0.45 * _damped_ring(t, t0, amp, 0.04, 22.0)
        acc[:, 1] += 0.35 * pulse
        gyro[:, 0] += _gauss_pulse(t, t0, float(rng.uniform(35, 52)), 0.03)
        drop = float(rng.uniform(0.0, 3.0))
        prev_speed = base_speed
        speed_end = max(0.0, base_speed - drop)
        mode = "two_wheeler"

    elif kind == "hard_braking":
        t0 = float(rng.uniform(0.35, 0.65))
        decel = float(rng.uniform(5.0, 7.5))
        window = np.where((t >= t0) & (t <= t0 + 0.9), np.sin(np.pi * np.clip((t - t0) / 0.9, 0, 1)), 0.0)
        acc[:, 0] -= decel * window * 1.25
        acc[:, 2] -= decel * window * 0.30
        gyro[:, 0] += 18.0 * window
        drop = float(rng.uniform(18.0, 28.0))
        prev_speed = base_speed + 4.0
        speed_end = max(0.0, prev_speed - drop)
        mode = "car" if rng.random() < 0.35 else "two_wheeler"

    elif kind == "harsh_cornering":
        t0 = float(rng.uniform(0.3, 0.55))
        amp = float(rng.uniform(140.0, 175.0))
        window = np.where((t >= t0) & (t <= t0 + 0.9), np.sin(np.pi * np.clip((t - t0) / 0.9, 0, 1)), 0.0)
        gyro[:, 2] += amp * window
        gyro[:, 1] += 0.25 * amp * window
        acc = _rotate_yz(acc, ori, t, t0, float(rng.uniform(17.0, 26.0)), ramp_s=0.35)
        drop = float(rng.uniform(0.0, 5.0))
        prev_speed = base_speed
        speed_end = max(0.0, base_speed - drop)
        mode = "two_wheeler"

    elif kind == "unusual_motion":
        t0 = float(rng.uniform(0.65, 0.95))
        amp = float(rng.uniform(29.0, 34.0))
        pulse = _gauss_pulse(t, t0, amp, 0.035)
        acc[:, 2] += pulse + 0.55 * _damped_ring(t, t0, amp, 0.09, 11.0)
        acc[:, 0] += 0.45 * pulse
        gyro[:, 0] += _gauss_pulse(t, t0, float(rng.uniform(80, 105)), 0.08)
        gyro[:, 1] += _gauss_pulse(t, t0, float(rng.uniform(35, 50)), 0.08)
        acc = _rotate_yz(acc, ori, t, t0, float(rng.uniform(10.0, 16.0)), ramp_s=0.2)
        drop = float(rng.uniform(10.0, 16.0))
        prev_speed = base_speed + 6.0
        speed_end = max(0.0, prev_speed - drop)
        post_immobility = float(rng.uniform(1.2, 2.0))
        mode = "two_wheeler"

    elif kind == "crash_impact":
        t0 = float(rng.uniform(0.75, 1.05))
        amp = float(rng.uniform(48.0, 68.0))
        pulse = _gauss_pulse(t, t0, amp, 0.03)
        ring = 0.5 * _damped_ring(t, t0, amp, 0.14, 9.0)
        acc[:, 0] += 0.5 * (pulse + ring)
        acc[:, 1] += 0.35 * (pulse + ring)
        acc[:, 2] += pulse + ring
        gyro[:, 0] += _damped_ring(t, t0, float(rng.uniform(230, 320)), 0.35, 2.2)
        gyro[:, 1] += _damped_ring(t, t0, float(rng.uniform(180, 260)), 0.35, 2.8)
        gyro[:, 2] += _gauss_pulse(t, t0, float(rng.uniform(90, 140)), 0.12)
        acc = _rotate_yz(acc, ori, t, t0, float(rng.uniform(30.0, 58.0)), ramp_s=0.16)
        drop = float(rng.uniform(25.0, 55.0))
        prev_speed = base_speed + 8.0
        speed_end = max(0.0, prev_speed - drop)
        post_immobility = float(rng.uniform(3.0, 8.0))
        mode = "two_wheeler" if rng.random() < 0.65 else "bicycle"

    elif kind == "device_drop":
        t_ff = float(rng.uniform(0.40, 0.60))
        t_imp = t_ff + float(rng.uniform(0.25, 0.34))
        ff_mask = (t >= t_ff) & (t < t_imp)
        acc[ff_mask] = rng.normal(0, 0.09, (int(ff_mask.sum()), 3))
        amp = float(rng.uniform(38.0, 56.0))
        pulse = _gauss_pulse(t, t_imp, amp, 0.02)
        acc[:, 2] += pulse + _damped_ring(t, t_imp, amp * 0.6, 0.11, 12.0)
        acc[:, 1] += 0.3 * pulse
        tumble_axis = rng.normal(0, 1, 3)
        tumble_axis /= np.linalg.norm(tumble_axis)
        for axis in range(3):
            gyro[:, axis] += tumble_axis[axis] * _damped_ring(t, t_imp, float(rng.uniform(230, 330)), 0.25, 2.0)
        acc = _rotate_yz(acc, ori, t, t_imp, float(rng.uniform(22.0, 45.0)), ramp_s=0.18)
        prev_speed = 0.0
        speed_end = 0.0
        post_immobility = float(rng.uniform(4.0, 7.0))
        mode = "pedestrian"

    expected_drop = max(0.0, prev_speed - speed_end)
    return {
        "kind": kind,
        "mode": mode,
        "samples": _samples_payload(t, acc, gyro),
        "speed_kmh": round(float(speed_end), 2),
        "prev_speed_kmh": round(float(prev_speed), 2),
        "post_immobility_s": round(post_immobility, 2) if post_immobility is not None else None,
        "expected_drop_kmh": round(expected_drop, 2),
    }
