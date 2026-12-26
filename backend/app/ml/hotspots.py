"""PREVENT: hazard / near-miss hotspot clustering with DBSCAN (haversine distance)."""
from __future__ import annotations

from datetime import datetime
from typing import Any

import numpy as np
from sklearn.cluster import DBSCAN

from ..utils import clamp, haversine_km, utcnow
from .risk_model import risk_level

EARTH_R_KM = 6371.0088
HOTSPOT_DISCLAIMER = (
    "Hotspots are DBSCAN clusters of community reports and are unverified. A cluster indicates repeated reporting, "
    "not a confirmed crash location."
)

TYPE_LABELS = {
    "pothole": "Pothole",
    "damaged_road": "Damaged road",
    "streetlight": "Poor lighting / visibility",
    "obstruction": "Road obstruction",
    "unsafe_crossing": "Unsafe crossing",
    "waterlogging": "Waterlogging",
    "speed_risk": "Speeding concern",
    "other": "Other hazard",
    "pedestrian_crossing": "Near-miss: pedestrian crossing",
    "junction": "Near-miss: junction",
    "curve": "Near-miss: curve",
    "school_zone": "Near-miss: school zone",
    "highway_merge": "Near-miss: highway merge",
    "rural_road": "Near-miss: rural road",
    "market_street": "Near-miss: market street",
}

SEVERITY_WEIGHTS = {"low": 0.7, "medium": 1.2, "high": 2.0}


def cluster_points(
    points: list[dict[str, Any]],
    *,
    eps_km: float = 0.25,
    min_samples: int = 2,
    radius_cap_km: float = 1.5,
) -> list[dict[str, Any]]:
    """Cluster weighted report points. Each point needs lat, lon, type, severity, weight, verified, created_at."""
    if len(points) < min_samples:
        return []
    coords = np.radians(np.array([[p["lat"], p["lon"]] for p in points], dtype=float))
    eps_rad = eps_km / EARTH_R_KM
    labels = DBSCAN(eps=eps_rad, min_samples=min_samples, metric="haversine").fit_predict(coords)

    clusters: list[dict[str, Any]] = []
    for label in sorted(set(labels)):
        if label == -1:
            continue
        members = [points[i] for i, lab in enumerate(labels) if lab == label]
        if len(members) < min_samples:
            continue
        lat = float(np.mean([m["lat"] for m in members]))
        lon = float(np.mean([m["lon"] for m in members]))
        # keep centroid on an actual member location to avoid impossible coordinates
        nearest_member = min(members, key=lambda m: haversine_km(lat, lon, m["lat"], m["lon"]))
        centroid_lat = round(float(lat), 5)
        centroid_lon = round(float(lon), 5)
        if haversine_km(centroid_lat, centroid_lon, nearest_member["lat"], nearest_member["lon"]) > 0.3:
            centroid_lat, centroid_lon = round(float(nearest_member["lat"]), 5), round(float(nearest_member["lon"]), 5)
        dists = [haversine_km(centroid_lat, centroid_lon, m["lat"], m["lon"]) for m in members]
        radius_m = round(min(max(max(dists) * 1000.0, 30.0), radius_cap_km * 1000.0), 1)

        types: dict[str, int] = {}
        severity: dict[str, int] = {"low": 0, "medium": 0, "high": 0}
        type_weights: dict[str, float] = {}
        total_weight = 0.0
        verified_count = 0
        near_miss_count = 0
        hazard_count = 0
        for m in members:
            t = m["type"]
            types[t] = types.get(t, 0) + 1
            sev = m.get("severity", "medium")
            if sev in severity:
                severity[sev] += 1
            w = float(m.get("weight", SEVERITY_WEIGHTS.get(sev, 1.0)))
            type_weights[t] = type_weights.get(t, 0.0) + w
            total_weight += w
            if m.get("verified"):
                verified_count += 1
            if m.get("kind") == "near_miss":
                near_miss_count += 1
            else:
                hazard_count += 1

        dominant_type = max(type_weights.items(), key=lambda kv: (kv[1], types[kv[0]]))[0]
        risk = round(100.0 * (1.0 - float(np.exp(-total_weight / 4.5))), 1)
        verified_share = verified_count / len(members)
        confidence = round(clamp(0.35 + 0.07 * len(members) + 0.15 * verified_share, 0.3, 0.9), 2)
        dates = [m["created_at"] for m in members if m.get("created_at") is not None]
        label_text = TYPE_LABELS.get(dominant_type, dominant_type)
        clusters.append(
            {
                "centroid_lat": centroid_lat,
                "centroid_lon": centroid_lon,
                "radius_m": radius_m,
                "report_count": len(members),
                "hazard_count": hazard_count,
                "near_miss_count": near_miss_count,
                "dominant_type": dominant_type,
                "types": types,
                "severity": severity,
                "risk_score": risk,
                "level": risk_level(risk),
                "confidence": confidence,
                "first_reported": min(dates).isoformat() if dates else None,
                "last_reported": max(dates).isoformat() if dates else None,
                "label": f"{label_text} hotspot — {len(members)} reports",
                "disclaimer": HOTSPOT_DISCLAIMER,
            }
        )

    clusters.sort(key=lambda c: (-c["risk_score"], -c["report_count"]))
    for idx, cluster in enumerate(clusters, start=1):
        cluster["cluster_id"] = f"HS-{idx:03d}"
        cluster["first_reported"] = datetime.fromisoformat(cluster["first_reported"]) if cluster["first_reported"] else None
        cluster["last_reported"] = datetime.fromisoformat(cluster["last_reported"]) if cluster["last_reported"] else None
    return clusters


def generated_at() -> datetime:
    return utcnow()
