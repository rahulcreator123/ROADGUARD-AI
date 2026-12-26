from __future__ import annotations

from typing import Any

from app.ml import synthetic


def make_window(
    session_id: str,
    kind: str = "crash_impact",
    seed: int = 42,
    *,
    latitude: float | None = None,
    longitude: float | None = None,
    client_event_id: str | None = None,
    source: str = "simulation",
    gps_accuracy_m: float = 12.0,
    note: str | None = None,
) -> dict[str, Any]:
    window = synthetic.generate_window(kind, seed=seed)
    payload: dict[str, Any] = {
        "session_id": session_id,
        "speed_kmh": window["speed_kmh"],
        "prev_speed_kmh": window["prev_speed_kmh"],
        "post_immobility_s": window["post_immobility_s"],
        "samples": window["samples"],
        "source": source,
        "note": note or f"test synthetic {kind} window",
    }
    if latitude is not None and longitude is not None:
        payload["latitude"] = latitude
        payload["longitude"] = longitude
        payload["gps_accuracy_m"] = gps_accuracy_m
    if client_event_id:
        payload["client_event_id"] = client_event_id
    return payload


def start_sim_session(client, headers, *, mode: str = "two_wheeler") -> str:
    resp = client.post("/api/sensors/sessions", json={"mode": mode, "source": "simulation"}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()["session_id"]


def near_point(segment: dict, dlat: float = 0.0002, dlon: float = 0.0002) -> tuple[float, float]:
    return round(float(segment["centroid_lat"]) + dlat, 5), round(float(segment["centroid_lon"]) + dlon, 5)
