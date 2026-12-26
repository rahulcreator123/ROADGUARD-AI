"""Deterministic synthetic demo dataset for ROADGUARD AI.

Everything seeded here is SIMULATED: road segments, community reports, incidents,
responder units and sensor windows are synthetic demonstration data (with a few
Chennai place names for context). No real crash, device or dispatch data is used.
"""
from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .database import SessionLocal, init_db
from .ml import near_miss_model, synthetic
from .ml.registry import ensure_models_trained
from .models import (
    AccidentIncident,
    AuditLog,
    EmergencyContact,
    HazardReport,
    IncidentAssignment,
    IncidentEvent,
    MonitoringSession,
    NearMissReport,
    Notification,
    Responder,
    RiskScore,
    RiskSnapshot,
    RoadSegment,
    SensorEvent,
    User,
    UserSettings,
)
from .schemas import SensorWindowIn
from .security import hash_password
from .services import incident_service, sensor_service
from .services.audit import log_audit
from .services.ids import next_public_id
from .services.notifications import create_notification
from .services.risk_service import recompute_all
from .utils import clamp, haversine_km, utcnow

SOURCE = "synthetic_demo"

DEMO_USERS: list[dict[str, Any]] = [
    {
        "email": "admin@roadguard.ai",
        "password": "Admin@2026",
        "name": "RoadGuard Admin",
        "role": "admin",
        "label": "Admin / judge workspace (moderation, ML registry, demo reset)",
        "consent": False,
        "share": False,
        "ack": False,
        "contacts": [],
    },
    {
        "email": "rider@roadguard.ai",
        "password": "Rider@2026",
        "name": "Meera Rider",
        "role": "user",
        "label": "Rider account with incident history and emergency contacts",
        "consent": True,
        "share": True,
        "ack": True,
        "contacts": [
            {"name": "Karthik Rider", "phone": "+91 98400 11221", "relation": "Spouse", "notify_on_incident": True},
            {"name": "Lakshmi Rider", "phone": "+91 98400 11222", "relation": "Parent", "notify_on_incident": True},
        ],
    },
    {
        "email": "priya@roadguard.ai",
        "password": "Priya@2026",
        "name": "Priya Commuter",
        "role": "user",
        "label": "Commuter with an active simulated escalated incident",
        "consent": True,
        "share": True,
        "ack": True,
        "contacts": [
            {"name": "Ramesh Commuter", "phone": "+91 98400 33441", "relation": "Family", "notify_on_incident": True},
        ],
    },
    {
        "email": "arjun@roadguard.ai",
        "password": "Arjun@2026",
        "name": "Arjun Volunteer",
        "role": "user",
        "label": "Community reporter (no sensor monitoring consent)",
        "consent": False,
        "share": True,
        "ack": False,
        "contacts": [],
    },
]

# (code, name, road_type, description, speed_limit, lanes, surface_quality, lighting_quality, geometry[lat, lon], district)
SEGMENT_SPECS: list[dict[str, Any]] = [
    {
        "code": "SEG-001",
        "name": "GST Road (NH-45) Highway Stretch",
        "road_type": "highway",
        "description": "Synthetic demo highway corridor (Tambaram–Chromepet) with high-speed traffic and service-lane conflicts.",
        "speed_limit_kmh": 70,
        "lanes": 4,
        "surface_quality": 0.55,
        "lighting_quality": 0.45,
        "geometry": [[12.9249, 80.1000], [12.9500, 80.0900], [12.9750, 80.0800], [12.9980, 80.0650]],
        "district": "Chennai South",
    },
    {
        "code": "SEG-002",
        "name": "Old Mahabalipuram Road (OMR) IT Corridor",
        "road_type": "urban_arterial",
        "description": "Synthetic demo arterial with IT-park commuter traffic and night-time speeding risk.",
        "speed_limit_kmh": 50,
        "lanes": 4,
        "surface_quality": 0.78,
        "lighting_quality": 0.80,
        "geometry": [[12.9850, 80.2450], [12.9700, 80.2420], [12.9550, 80.2380], [12.9400, 80.2340]],
        "district": "Chennai South",
    },
    {
        "code": "SEG-003",
        "name": "Guindy–Velachery School Zone Link",
        "road_type": "school_zone",
        "description": "Synthetic demo school-zone link with morning child-crossing exposure and repeated near misses.",
        "speed_limit_kmh": 30,
        "lanes": 2,
        "surface_quality": 0.72,
        "lighting_quality": 0.65,
        "geometry": [[13.0067, 80.2206], [13.0000, 80.2180], [12.9930, 80.2150], [12.9860, 80.2120]],
        "district": "Chennai Central",
    },
    {
        "code": "SEG-004",
        "name": "NH-48 Chennai–Bengaluru Rural Stretch",
        "road_type": "rural",
        "description": "Synthetic demo rural highway with long unlit sections and higher travel speeds.",
        "speed_limit_kmh": 80,
        "lanes": 2,
        "surface_quality": 0.50,
        "lighting_quality": 0.25,
        "geometry": [[13.0500, 80.0500], [13.0750, 80.0350], [13.1000, 80.0200]],
        "district": "Chennai West",
    },
    {
        "code": "SEG-005",
        "name": "East Coast Road (ECR) Coastal Stretch",
        "road_type": "urban_arterial",
        "description": "Synthetic demo coastal road with weekend leisure traffic and curve-related near misses.",
        "speed_limit_kmh": 60,
        "lanes": 2,
        "surface_quality": 0.70,
        "lighting_quality": 0.55,
        "geometry": [[12.9500, 80.2600], [12.9350, 80.2620], [12.9200, 80.2650], [12.9050, 80.2680]],
        "district": "Chennai South",
    },
    {
        "code": "SEG-006",
        "name": "Velachery Main Road Market Stretch",
        "road_type": "market_street",
        "description": "Synthetic demo market street with pedestrian, vendor and parking conflicts.",
        "speed_limit_kmh": 40,
        "lanes": 2,
        "surface_quality": 0.60,
        "lighting_quality": 0.50,
        "geometry": [[12.9800, 80.2150], [12.9750, 80.2100], [12.9700, 80.2050]],
        "district": "Chennai South",
    },
    {
        "code": "SEG-007",
        "name": "Anna Salai Central Arterial",
        "road_type": "urban_arterial",
        "description": "Synthetic demo central arterial with metro-construction diversions and late-night speeding.",
        "speed_limit_kmh": 50,
        "lanes": 3,
        "surface_quality": 0.80,
        "lighting_quality": 0.85,
        "geometry": [[13.0650, 80.2600], [13.0550, 80.2550], [13.0450, 80.2500]],
        "district": "Chennai Central",
    },
    {
        "code": "SEG-008",
        "name": "Guindy Junction",
        "road_type": "junction",
        "description": "Synthetic demo multi-arm junction with mixed traffic, signal conflicts and pedestrian crossings.",
        "speed_limit_kmh": 40,
        "lanes": 4,
        "surface_quality": 0.75,
        "lighting_quality": 0.70,
        "geometry": [[13.0060, 80.2190], [13.0075, 80.2205], [13.0090, 80.2215]],
        "district": "Chennai Central",
    },
    {
        "code": "SEG-009",
        "name": "Pallavaram–Thoraipakkam Radial Road",
        "road_type": "urban_arterial",
        "description": "Synthetic demo radial connector with unlit stretches and junction conflicts.",
        "speed_limit_kmh": 50,
        "lanes": 2,
        "surface_quality": 0.62,
        "lighting_quality": 0.50,
        "geometry": [[12.9700, 80.1900], [12.9850, 80.2050], [12.9950, 80.2200]],
        "district": "Chennai South",
    },
    {
        "code": "SEG-010",
        "name": "T. Nagar Market Loop",
        "road_type": "market_street",
        "description": "Synthetic demo shopping-district loop with crowding, stalls and waterlogging.",
        "speed_limit_kmh": 30,
        "lanes": 2,
        "surface_quality": 0.65,
        "lighting_quality": 0.60,
        "geometry": [[13.0400, 80.2300], [13.0450, 80.2350], [13.0480, 80.2400]],
        "district": "Chennai Central",
    },
    {
        "code": "SEG-011",
        "name": "Adyar–Besant Nagar Link Road",
        "road_type": "urban_arterial",
        "description": "Synthetic demo neighbourhood link road with moderate traffic and cycle-lane conflicts.",
        "speed_limit_kmh": 50,
        "lanes": 2,
        "surface_quality": 0.74,
        "lighting_quality": 0.72,
        "geometry": [[13.0000, 80.2500], [13.0100, 80.2600], [13.0200, 80.2700]],
        "district": "Chennai South",
    },
    {
        "code": "SEG-012",
        "name": "Tambaram–Chengalpattu Rural Road",
        "road_type": "rural",
        "description": "Synthetic demo rural connector with poor lighting and low report density.",
        "speed_limit_kmh": 60,
        "lanes": 2,
        "surface_quality": 0.50,
        "lighting_quality": 0.30,
        "geometry": [[12.9000, 80.0600], [12.8750, 80.0450], [12.8500, 80.0300]],
        "district": "Chennai West",
    },
]

# (name, kind, phone, base_lat, base_lon)
RESPONDER_SPECS: list[tuple[str, str, str, float, float]] = [
    ("Sim Ambulance 108-A", "ambulance", "108 (simulated unit A)", 13.0067, 80.2206),
    ("Sim Ambulance 108-B", "ambulance", "108 (simulated unit B)", 12.9780, 80.2180),
    ("Sim Police Patrol 21", "police", "100 (simulated patrol 21)", 13.0110, 80.2220),
    ("Sim Police Patrol 33", "police", "100 (simulated patrol 33)", 12.9250, 80.1000),
    ("Sim Highway Patrol 7", "patrol", "103 (simulated highway patrol 7)", 12.9420, 80.0860),
    ("Sim Towing Unit 4", "towing", "simulated towing unit 4", 12.9950, 80.2300),
    ("Sim Volunteer Responder", "volunteer", "simulated volunteer", 12.9820, 80.2170),
]

# (segment, dlat, dlon, type, severity, status, corroboration, days_ago, location_text, description)
HAZARD_SPECS: list[tuple[str, float, float, str, str, str, int, int, str, str]] = [
    ("SEG-001", 0.0006, 0.0004, "pothole", "high", "verified", 3, 5, "GST Road near Chromepet", "Deep pothole after Chromepet flyover; two-wheelers swerve into the next lane."),
    ("SEG-001", -0.0012, 0.0008, "damaged_road", "medium", "reported", 1, 9, "GST Road near Tambaram", "Cracked and broken lane edge along the left shoulder."),
    ("SEG-001", 0.0010, -0.0006, "speed_risk", "high", "verified", 2, 3, "GST Road service lane", "Two-wheelers speeding on the service lane during morning rush."),
    ("SEG-001", -0.0004, -0.0009, "streetlight", "medium", "resolved", 0, 12, "GST Road near Pallavaram", "Stretch near the bus stop was unlit; since repaired (moderated demo entry)."),
    ("SEG-001", 0.0009, 0.0009, "obstruction", "low", "rejected", 0, 7, "GST Road near airport exit", "Obstruction report could not be verified during moderation (demo entry)."),
    ("SEG-001", -0.0008, 0.0002, "pothole", "medium", "resolved", 1, 18, "GST Road near Chromepet", "Pothole reported earlier; filled by patch work (moderated demo entry)."),
    ("SEG-001", 0.0002, -0.0004, "waterlogging", "low", "rejected", 0, 20, "GST Road near Tambaram", "Duplicate report that could not be verified (moderated demo entry)."),
    ("SEG-002", 0.0004, 0.0003, "pothole", "medium", "reported", 1, 6, "OMR near Perungudi", "Pothole at the OMR service lane entry."),
    ("SEG-002", -0.0006, 0.0005, "speed_risk", "high", "verified", 2, 4, "OMR near Thoraipakkam", "Speeding IT-corridor traffic during late-night hours."),
    ("SEG-002", 0.0007, -0.0004, "streetlight", "low", "reported", 0, 10, "OMR near Karapakkam", "Flickering streetlight above the pedestrian walkway."),
    ("SEG-002", -0.0003, -0.0007, "obstruction", "medium", "reported", 0, 8, "OMR near Sholinganallur", "Broken-down truck on the shoulder near the junction."),
    ("SEG-003", 0.0002, 0.0001, "pothole", "high", "verified", 3, 2, "Guindy–Velachery link near school gate", "Deep pothole at the school crossing used by children every morning."),
    ("SEG-003", -0.0003, 0.0002, "speed_risk", "high", "verified", 2, 4, "School zone near Velachery", "Vehicles speeding during school drop and pick-up hours."),
    ("SEG-003", 0.0001, -0.0003, "damaged_road", "medium", "reported", 1, 5, "School zone crossing", "Speed-breaker paint worn out; the hump is hard to see."),
    ("SEG-003", -0.0002, 0.0003, "unsafe_crossing", "high", "verified", 2, 3, "Guindy–Velachery link", "Faded zebra crossing and missing stop line near the school gate."),
    ("SEG-003", 0.0004, 0.0004, "streetlight", "medium", "reported", 1, 6, "School zone junction", "Streetlight not working at the pedestrian crossing."),
    ("SEG-004", 0.0004, 0.0002, "streetlight", "high", "reported", 1, 8, "NH-48 rural stretch", "Long unlit rural stretch with no working streetlights."),
    ("SEG-004", -0.0005, 0.0004, "pothole", "high", "verified", 2, 5, "NH-48 near the toll bypass", "Large crater on the highway shoulder."),
    ("SEG-004", 0.0008, 0.0005, "damaged_road", "medium", "reported", 0, 10, "NH-48 rural service road", "Broken road edge and loose gravel after rain."),
    ("SEG-004", -0.0006, -0.0005, "waterlogging", "low", "reported", 0, 12, "NH-48 bypass", "Water pooling on the shoulder after overnight rain."),
    ("SEG-005", 0.0005, -0.0002, "pothole", "medium", "reported", 1, 7, "ECR near Akkarai", "Pothole near the ECR junction curve."),
    ("SEG-005", -0.0004, 0.0003, "speed_risk", "medium", "reported", 0, 6, "ECR coastal stretch", "Weekend speeding by cars and motorcycles on the coastal stretch."),
    ("SEG-005", 0.0002, 0.0004, "streetlight", "low", "reported", 0, 11, "ECR near Panaiyur", "Dim street lighting along the beachside stretch."),
    ("SEG-006", 0.0004, 0.0001, "pothole", "high", "verified", 2, 3, "Velachery Main Road market", "Multiple potholes on the market stretch."),
    ("SEG-006", -0.0003, 0.0003, "obstruction", "high", "verified", 1, 2, "Velachery market", "Vendors and parked two-wheelers blocking the footpath and road edge."),
    ("SEG-006", 0.0002, -0.0003, "damaged_road", "medium", "reported", 1, 5, "Velachery Main Road", "Uneven road patch causing two-wheelers to wobble."),
    ("SEG-006", -0.0005, -0.0002, "streetlight", "medium", "reported", 0, 9, "Velachery bus stand", "Streetlight not working near the bus stand."),
    ("SEG-007", 0.0003, 0.0003, "pothole", "medium", "reported", 1, 8, "Anna Salai near Teynampet", "Pothole on the left lane of Anna Salai."),
    ("SEG-007", -0.0003, 0.0002, "streetlight", "low", "reported", 0, 13, "Anna Salai near Nandanam", "Flickering streetlights near the metro station."),
    ("SEG-007", 0.0005, -0.0002, "speed_risk", "medium", "reported", 0, 6, "Anna Salai central stretch", "Late-night speeding on the central arterial road."),
    ("SEG-008", 0.0002, 0.0001, "obstruction", "high", "verified", 2, 4, "Guindy Junction", "Autos parked in the junction box blocking turning vehicles."),
    ("SEG-008", -0.0002, 0.0002, "speed_risk", "high", "verified", 1, 6, "Guindy Junction east arm", "Frequent signal jumping and speeding at the junction."),
    ("SEG-008", 0.0003, -0.0002, "damaged_road", "medium", "reported", 1, 7, "Guindy Junction", "Broken median kerb and uneven patch at the turn."),
    ("SEG-008", -0.0001, -0.0003, "unsafe_crossing", "medium", "reported", 1, 5, "Guindy Junction", "Pedestrians crossing against the signal during peak hours."),
    ("SEG-009", 0.0004, -0.0003, "pothole", "medium", "reported", 1, 9, "Pallavaram–Thoraipakkam road", "Pothole on the radial road near the bus stop."),
    ("SEG-009", -0.0004, 0.0003, "streetlight", "low", "reported", 0, 12, "Near Keelkattalai", "Unlit stretch along the radial road."),
    ("SEG-009", 0.0003, 0.0004, "damaged_road", "medium", "reported", 0, 8, "Near Kovilambakkam", "Cracked road surface along the two-lane stretch."),
    ("SEG-010", 0.0002, -0.0001, "obstruction", "high", "verified", 2, 3, "T. Nagar market loop", "Temporary stalls blocking the carriageway in the evening."),
    ("SEG-010", -0.0003, 0.0002, "pothole", "medium", "reported", 1, 6, "T. Nagar bus stop", "Pothole near the bus stop."),
    ("SEG-010", 0.0004, 0.0003, "waterlogging", "medium", "reported", 0, 4, "T. Nagar market", "Waterlogging after rain makes the market street slippery."),
    ("SEG-011", 0.0003, 0.0002, "pothole", "low", "reported", 0, 10, "Adyar–Besant Nagar link", "Small pothole near the cycle lane."),
    ("SEG-011", -0.0003, -0.0002, "streetlight", "low", "reported", 0, 14, "Besant Nagar link", "Streetlight outage near the park entrance."),
    ("SEG-012", 0.0003, 0.0002, "damaged_road", "medium", "reported", 1, 9, "Tambaram–Chengalpattu rural road", "Road edge erosion near the village culvert."),
    ("SEG-012", -0.0004, -0.0002, "streetlight", "low", "reported", 0, 15, "Tambaram–Chengalpattu road", "No working streetlights on the rural stretch."),
]

# (segment, dlat, dlon, context, party, severity, speed, hour, lighting, days_ago, description, status, reporter_email)
NEAR_MISS_SPECS: list[tuple[str, float, float, str, str, str, float, int, str, int, str, str, str]] = [
    ("SEG-003", 0.0001, 0.0001, "school_zone", "two_wheeler", "medium", 35.0, 8, "daylight", 3, "Two-wheeler braked hard when a child stepped onto the school crossing.", "verified", "rider@roadguard.ai"),
    ("SEG-003", -0.0002, 0.0002, "school_zone", "pedestrian", "high", 30.0, 8, "daylight", 4, "Child stepped onto the zebra crossing; an SUV swerved and missed by inches.", "verified", "rider@roadguard.ai"),
    ("SEG-003", 0.0003, -0.0001, "school_zone", "two_wheeler", "high", 40.0, 15, "daylight", 2, "Near miss with a school van exiting the gate.", "reported", "rider@roadguard.ai"),
    ("SEG-003", -0.0001, -0.0002, "school_zone", "cyclist", "medium", 25.0, 9, "daylight", 5, "Cyclist cut off by a turning car at the zebra crossing.", "verified", "rider@roadguard.ai"),
    ("SEG-001", 0.0004, 0.0003, "highway_merge", "two_wheeler", "high", 65.0, 19, "night", 4, "Two-wheeler merged without looking; the car braked hard on GST Road.", "verified", "rider@roadguard.ai"),
    ("SEG-012", 0.0002, -0.0003, "curve", "car", "medium", 55.0, 22, "night", 6, "Car drifted across the lane on a dark curve along the rural road.", "reported", "rider@roadguard.ai"),
    ("SEG-002", 0.0002, 0.0002, "junction", "car", "high", 50.0, 18, "dusk", 3, "Car jumped the signal at the OMR junction; pedestrians scattered.", "verified", "priya@roadguard.ai"),
    ("SEG-002", -0.0002, 0.0003, "highway_merge", "two_wheeler", "medium", 45.0, 9, "daylight", 5, "Two-wheeler squeezed between a bus and a car during a merge.", "reported", "priya@roadguard.ai"),
    ("SEG-004", 0.0002, -0.0002, "rural_road", "bus_truck", "high", 70.0, 21, "low_visibility", 4, "Truck overtook on a curve along the unlit rural highway.", "verified", "priya@roadguard.ai"),
    ("SEG-005", 0.0003, 0.0002, "curve", "two_wheeler", "medium", 50.0, 17, "dusk", 6, "Two-wheeler leaned wide on the ECR curve near a pedestrian.", "reported", "priya@roadguard.ai"),
    ("SEG-006", -0.0002, 0.0002, "market_street", "pedestrian", "high", 25.0, 18, "dusk", 2, "Pedestrian stepped between parked vehicles at the market; scooter swerved.", "verified", "priya@roadguard.ai"),
    ("SEG-008", 0.0002, 0.0001, "junction", "two_wheeler", "high", 45.0, 13, "daylight", 3, "Two-wheeler crossed the junction as a bus turned across its path.", "verified", "priya@roadguard.ai"),
    ("SEG-010", 0.0001, 0.0002, "market_street", "pedestrian", "medium", 20.0, 19, "night", 5, "Shopper stepped onto the road between stalls at night.", "reported", "arjun@roadguard.ai"),
    ("SEG-011", -0.0002, -0.0001, "junction", "cyclist", "low", 25.0, 7, "daylight", 8, "Cyclist and car came close at the link road junction.", "reported", "arjun@roadguard.ai"),
    ("SEG-009", 0.0002, -0.0002, "junction", "two_wheeler", "medium", 50.0, 20, "night", 7, "Two-wheeler nearly hit a pedestrian crossing at the radial road junction.", "reported", "arjun@roadguard.ai"),
    ("SEG-007", 0.0001, 0.0001, "pedestrian_crossing", "pedestrian", "low", 25.0, 10, "daylight", 6, "Reported near miss later marked as a duplicate during moderation (rejected demo entry).", "rejected", "rider@roadguard.ai"),
]

SEED_SCENARIO_HISTORY_DAYS = 20


def _segment_centroid(coords: list[list[float]]) -> tuple[float, float]:
    lat = sum(c[0] for c in coords) / len(coords)
    lon = sum(c[1] for c in coords) / len(coords)
    return lat, lon


def _segment_length_km(coords: list[list[float]]) -> float:
    total = 0.0
    for a, b in zip(coords, coords[1:]):
        total += haversine_km(a[0], a[1], b[0], b[1])
    return round(total, 2)


def _point(segment: RoadSegment, dlat: float, dlon: float) -> tuple[float, float]:
    return round(segment.centroid_lat + dlat, 5), round(segment.centroid_lon + dlon, 5)


def _create_user(db: Session, spec: dict[str, Any]) -> User:
    user = User(
        email=spec["email"].lower(),
        name=spec["name"],
        password_hash=hash_password(spec["password"]),
        role=spec["role"],
        is_active=True,
    )
    db.add(user)
    db.flush()
    db.add(
        UserSettings(
            user_id=user.id,
            share_reports_anonymously=spec["share"],
            sensor_monitoring_consent=spec["consent"],
            location_permission_ack=spec["ack"],
            notify_emergency_contacts=True,
            data_retention_days=365,
            demo_mode=True,
        )
    )
    for contact in spec["contacts"]:
        db.add(EmergencyContact(user_id=user.id, **contact))
    db.flush()
    return user


def seed_database(db: Session) -> dict[str, Any]:
    """Seed all demo tables into an empty database. Returns counts."""
    ensure_models_trained()
    now = utcnow()
    users_by_email = {spec["email"]: _create_user(db, spec) for spec in DEMO_USERS}
    admin = users_by_email["admin@roadguard.ai"]
    rider = users_by_email["rider@roadguard.ai"]
    priya = users_by_email["priya@roadguard.ai"]
    arjun = users_by_email["arjun@roadguard.ai"]

    responders: list[Responder] = []
    for name, kind, phone, lat, lon in RESPONDER_SPECS:
        responder = Responder(name=name, kind=kind, phone=phone, base_lat=lat, base_lon=lon, status="available", is_simulated=True)
        db.add(responder)
        responders.append(responder)
    db.flush()

    segments: dict[str, RoadSegment] = {}
    for spec in SEGMENT_SPECS:
        coords = spec["geometry"]
        lat, lon = _segment_centroid(coords)
        segment = RoadSegment(
            code=spec["code"],
            name=spec["name"],
            road_type=spec["road_type"],
            description=spec["description"],
            length_km=_segment_length_km(coords),
            speed_limit_kmh=spec["speed_limit_kmh"],
            lanes=spec["lanes"],
            surface_quality=spec["surface_quality"],
            lighting_quality=spec["lighting_quality"],
            geometry=coords,
            centroid_lat=round(lat, 6),
            centroid_lon=round(lon, 6),
            district=spec["district"],
            source=SOURCE,
            created_at=now - timedelta(days=45),
        )
        db.add(segment)
        segments[spec["code"]] = segment
    db.flush()

    reporters = [rider, priya, arjun, admin]
    hazards: list[HazardReport] = []
    for i, (code, dlat, dlon, htype, severity, status, corr, days_ago, loc_text, desc) in enumerate(HAZARD_SPECS):
        seg = segments[code]
        lat, lon = _point(seg, dlat, dlon)
        created = now - timedelta(days=days_ago, hours=(i * 3) % 11)
        reporter = reporters[i % 3]
        hazard = HazardReport(
            public_id=next_public_id(db, HazardReport, HazardReport.public_id, "RG-HZ-"),
            user_id=reporter.id,
            segment_id=seg.id,
            type=htype,
            severity=severity,
            description=desc,
            latitude=lat,
            longitude=lon,
            accuracy_m=20.0,
            location_text=loc_text,
            status=status,
            corroboration_count=corr,
            source="seed",
            created_at=created,
            updated_at=created,
        )
        if status in ("resolved", "rejected"):
            hazard.moderated_by = admin.id
            hazard.moderated_at = created + timedelta(days=1)
        db.add(hazard)
        db.flush()
        hazards.append(hazard)
    db.flush()

    for hazard in hazards:
        if hazard.status in ("resolved", "rejected"):
            log_audit(
                db,
                action="hazard.moderate",
                user=admin,
                entity_type="hazard",
                entity_id=hazard.public_id,
                detail=f"Seeded moderation: status={hazard.status}",
            )

    users_by_email = {u.email: u for u in users_by_email.values()}
    near_misses: list[NearMissReport] = []
    for i, (code, dlat, dlon, context, party, severity, speed, hour, lighting, days_ago, desc, status, email) in enumerate(NEAR_MISS_SPECS):
        seg = segments[code]
        lat, lon = _point(seg, dlat, dlon)
        created = now - timedelta(days=days_ago, hours=(i * 2) % 9)
        payload = {
            "context": context,
            "involved_party": party,
            "lighting": lighting,
            "perceived_speed_kmh": speed,
            "hour": hour,
        }
        classification = near_miss_model.classify(payload)
        nm = NearMissReport(
            public_id=next_public_id(db, NearMissReport, NearMissReport.public_id, "RG-NM-"),
            user_id=users_by_email[email].id,
            segment_id=seg.id,
            context=context,
            involved_party=party,
            severity=severity,
            perceived_speed_kmh=speed,
            hour=hour,
            lighting=lighting,
            description=desc,
            latitude=lat,
            longitude=lon,
            accuracy_m=20.0,
            location_text=seg.name,
            pattern=classification["pattern"],
            pattern_confidence=classification["confidence"],
            probabilities=classification["probabilities"],
            key_factors=classification["key_factors"],
            status=status,
            source="seed",
            created_at=created,
            updated_at=created,
        )
        if status == "rejected":
            nm.moderated_by = admin.id
            nm.moderated_at = created + timedelta(days=1)
        db.add(nm)
        near_misses.append(nm)
        db.flush()
        log_audit(
            db,
            action="near_miss.create",
            user=users_by_email[email],
            entity_type="near_miss",
            entity_id=nm.public_id,
            detail=f"seed; pattern={nm.pattern}; status={status}",
        )
        if status == "rejected":
            log_audit(db, action="near_miss.moderate", user=admin, entity_type="near_miss", entity_id=nm.public_id, detail="Seeded moderation: status=rejected")
    db.flush()

    sessions, sensor_events, seeded_incidents = _seed_sensor_flows(db, now, users_by_email, segments, reporters)

    recompute_all(db, now)

    snapshots_created = _seed_risk_history(db, now)

    # Seed notifications that depend on computed risk.
    seeded_notifications = _seed_notifications(db, now, users_by_email, segments)

    log_audit(
        db,
        action="seed.database",
        actor="system",
        entity_type="workspace",
        entity_id="demo",
        detail=(
            f"Seeded synthetic demo workspace: {len(users_by_email)} users, {len(segments)} segments, "
            f"{len(hazards)} hazards, {len(near_misses)} near misses, {len(sensor_events)} sensor events, "
            f"{len(seeded_incidents)} incidents."
        ),
    )
    db.flush()

    return {
        "users": len(users_by_email),
        "segments": len(segments),
        "responders": len(responders),
        "hazards": len(hazards),
        "hazards_active": sum(1 for h in hazards if h.status in ("reported", "verified")),
        "near_misses": len(near_misses),
        "near_misses_active": sum(1 for n in near_misses if n.status != "rejected"),
        "sessions": len(sessions),
        "sensor_events": len(sensor_events),
        "incidents": len(seeded_incidents),
        "incident_public_ids": [inc.public_id for inc in seeded_incidents],
        "notifications": seeded_notifications,
        "risk_history_snapshots": snapshots_created,
    }


def _window_payload(
    *,
    session_id: str,
    kind: str,
    seed: int,
    timestamp: datetime,
    lat: float,
    lon: float,
    accuracy_m: float = 15.0,
    note: str | None = None,
) -> SensorWindowIn:
    window = synthetic.generate_window(kind, seed=seed)
    return SensorWindowIn(
        session_id=session_id,
        timestamp=timestamp,
        latitude=lat,
        longitude=lon,
        gps_accuracy_m=accuracy_m,
        speed_kmh=window["speed_kmh"],
        prev_speed_kmh=window["prev_speed_kmh"],
        post_immobility_s=window["post_immobility_s"],
        samples=window["samples"],
        source="simulation",
        note=note or f"Seeded synthetic {kind} window",
    )


def _seed_sensor_flows(
    db: Session,
    now: datetime,
    users: dict[str, User],
    segments: dict[str, RoadSegment],
    reporters: list[User],
) -> tuple[list[MonitoringSession], list[SensorEvent], list[AccidentIncident]]:
    """Create three monitoring sessions with sensor windows and realistic incident lifecycles."""
    rider, priya = users["rider@roadguard.ai"], users["priya@roadguard.ai"]
    sessions: list[MonitoringSession] = []
    events: list[SensorEvent] = []
    incidents: list[AccidentIncident] = []

    # --- 1. Meera: simulated crash window -> confirmed -> escalated -> resolved (ECR)
    seg1 = segments["SEG-005"]
    lat1, lon1 = _point(seg1, 0.0002, 0.0002)
    s1 = sensor_service.create_session(db, rider, mode="two_wheeler", source="simulation")
    s1.started_at = now - timedelta(hours=3)
    for idx, (kind, seed) in enumerate([("normal", 3), ("pothole_jolt", 2), ("hard_braking", 5), ("unusual_motion", 42), ("crash_impact", 42)]):
        payload = _window_payload(
            session_id=s1.session_id,
            kind=kind,
            seed=seed,
            timestamp=now - timedelta(hours=3) + timedelta(seconds=20 * idx),
            lat=lat1,
            lon=lon1,
        )
        result = sensor_service.ingest_window(db, rider, payload)
        events.append(result["event"])
        if result["incident"] is not None:
            incident = result["incident"]
            incidents.append(incident)
            incident_service.confirm_incident(db, incident, rider, note="Seeded demo: rider confirmed a crash-like event in simulation.")
            incident_service.escalate_incident(
                db,
                incident,
                rider,
                reason="operator",
                note="Seeded demo: simulated dispatch started after rider confirmation. No real services contacted.",
            )
            db.flush()
            for assignment in list(incident.assignments):
                for status in ("accepted", "en_route", "on_scene", "completed"):
                    incident_service.advance_assignment(
                        db,
                        incident,
                        assignment.id,
                        status,
                        rider,
                        note=f"Seeded simulation: {assignment.responder.name} marked {status.replace('_', ' ')}.",
                    )
            incident_service.resolve_incident(
                db,
                incident,
                rider,
                note="Seeded demo: incident resolved after simulated responders completed (simulation only).",
            )
    sensor_service.stop_session(db, s1)
    s1.ended_at = now - timedelta(hours=2, minutes=55)
    sessions.append(s1)

    # --- 2. Meera: crash-like window -> awaiting confirmation -> user marks false alarm
    seg2 = segments["SEG-002"]
    lat2, lon2 = _point(seg2, -0.0002, 0.0003)
    s2 = sensor_service.create_session(db, rider, mode="two_wheeler", source="simulation")
    s2.started_at = now - timedelta(hours=2)
    for idx, (kind, seed) in enumerate([("normal", 5), ("pothole_jolt", 3), ("hard_braking", 2), ("unusual_motion", 42), ("crash_impact", 2)]):
        payload = _window_payload(
            session_id=s2.session_id,
            kind=kind,
            seed=seed,
            timestamp=now - timedelta(hours=2) + timedelta(seconds=25 * idx),
            lat=lat2,
            lon=lon2,
        )
        result = sensor_service.ingest_window(db, rider, payload)
        events.append(result["event"])
        if result["incident"] is not None:
            incident = result["incident"]
            incidents.append(incident)
            incident_service.cancel_incident(
                db,
                incident,
                rider,
                note="Seeded demo: rider marked the alert as a false alarm (phone mount fell; rider safe).",
            )
    sensor_service.stop_session(db, s2)
    s2.ended_at = now - timedelta(hours=1, minutes=55)
    sessions.append(s2)

    # --- 3. Priya: crash-like window -> confirmed -> escalated (active simulated dispatch)
    seg8 = segments["SEG-008"]
    lat3, lon3 = _point(seg8, 0.0003, -0.0001)
    s3 = sensor_service.create_session(db, priya, mode="two_wheeler", source="simulation")
    s3.started_at = now - timedelta(minutes=25)
    for idx, (kind, seed) in enumerate([("pothole_jolt", 5), ("normal", 7), ("unusual_motion", 5), ("crash_impact", 5)]):
        payload = _window_payload(
            session_id=s3.session_id,
            kind=kind,
            seed=seed,
            timestamp=now - timedelta(minutes=25) + timedelta(seconds=30 * idx),
            lat=lat3,
            lon=lon3,
        )
        result = sensor_service.ingest_window(db, priya, payload)
        events.append(result["event"])
        if result["incident"] is not None:
            incident = result["incident"]
            incidents.append(incident)
            incident_service.confirm_incident(db, incident, priya, note="Seeded demo: commuter confirmed a crash-like event in simulation.")
            incident_service.escalate_incident(
                db,
                incident,
                priya,
                reason="operator",
                note="Seeded demo: simulated dispatch started after confirmation. No real emergency service was contacted.",
            )
            db.flush()
            if incident.assignments:
                first = incident.assignments[0]
                incident_service.advance_assignment(db, incident, first.id, "accepted", priya, note="Seeded simulation: responder accepted.")
                incident_service.advance_assignment(db, incident, first.id, "en_route", priya, note="Seeded simulation: responder en route.")
    sensor_service.stop_session(db, s3)
    s3.ended_at = now - timedelta(minutes=1)
    sessions.append(s3)

    db.flush()
    return sessions, events, incidents


def _seed_risk_history(db: Session, now: datetime) -> int:
    """Create 20 days of clearly synthetic historical risk snapshots per segment."""
    today = now.date()
    rows = db.scalars(select(RiskScore).order_by(RiskScore.segment_id)).all()
    slopes = [0.55, -0.25, 0.35, -0.10, 0.30, 0.45, 0.05, 0.25, -0.05, 0.25, 0.00, -0.15]
    created = 0
    for row in rows:
        slope = slopes[(row.segment_id - 1) % len(slopes)]
        for days_back in range(SEED_SCENARIO_HISTORY_DAYS, 0, -1):
            day = today - timedelta(days=days_back)
            base = row.score - slope * days_back
            wave = 1.7 * math.sin((days_back + row.segment_id * 1.7) / 2.6)
            ripple = 0.8 * math.sin((days_back * 1.9) + row.segment_id)
            score = round(clamp(base + wave + ripple, 5.0, 95.0), 1)
            level = (
                "low" if score < 25 else "moderate" if score < 50 else "high" if score < 75 else "critical"
            )
            existing = db.scalar(
                select(RiskSnapshot.id).where(RiskSnapshot.segment_id == row.segment_id, RiskSnapshot.snapshot_date == day)
            )
            if existing is None:
                db.add(RiskSnapshot(segment_id=row.segment_id, snapshot_date=day, score=score, level=level))
                created += 1
    db.flush()
    return created


def _seed_notifications(db: Session, now: datetime, users: dict[str, User], segments: dict[str, RoadSegment]) -> int:
    rider, priya, admin = users["rider@roadguard.ai"], users["priya@roadguard.ai"], users["admin@roadguard.ai"]
    count_before = db.scalar(select(func.count(Notification.id))) or 0

    def top_driver(row: RiskScore) -> str:
        factors = sorted(row.factors or [], key=lambda f: f.get("points", 0), reverse=True)
        return factors[0]["label"].lower() if factors else "mixed factors"

    welcome = create_notification(
        db,
        user_id=rider.id,
        type="welcome",
        title="Welcome to ROADGUARD AI (synthetic demo workspace)",
        message=(
            "This workspace is pre-loaded with synthetic demo data. Explore the Risk Map, report hazards, "
            "test sensor windows in Rider Safety, and walk through the simulated Emergency Response Centre. "
            "For a real emergency in India, call 112."
        ),
        severity="info",
    )
    welcome.created_at = now - timedelta(hours=4)

    seg3 = segments["SEG-003"]
    risk3 = db.scalar(select(RiskScore).where(RiskScore.segment_id == seg3.id))
    if risk3 is not None:
        alert = create_notification(
            db,
            user_id=rider.id,
            type="risk_alert",
            title=f"{risk3.level.title()} composite risk on {seg3.name}",
            message=(
                f"Risk index {risk3.score}/100 on {seg3.code} {seg3.name}. Main driver: {top_driver(risk3)}. "
                "This is a composite road-risk index (not a crash probability). Consider a slower route or extra caution."
            ),
            severity="warning" if risk3.level in ("high", "critical") else "info",
        )
        alert.created_at = now - timedelta(hours=1)

    welcome_priya = create_notification(
        db,
        user_id=priya.id,
        type="welcome",
        title="Welcome to ROADGUARD AI (synthetic demo workspace)",
        message="Your account includes an active simulated incident so you can explore the Emergency Response Centre.",
        severity="info",
    )
    welcome_priya.created_at = now - timedelta(hours=3)

    seg8 = segments["SEG-008"]
    risk8 = db.scalar(select(RiskScore).where(RiskScore.segment_id == seg8.id))
    if risk8 is not None:
        alert_priya = create_notification(
            db,
            user_id=priya.id,
            type="risk_alert",
            title=f"{risk8.level.title()} composite risk near {seg8.name}",
            message=(
                f"Risk index {risk8.score}/100 on {seg8.code} {seg8.name}. Main driver: {top_driver(risk8)}. "
                "Composite road-risk index only — not a crash probability."
            ),
            severity="warning" if risk8.level in ("high", "critical") else "info",
        )
        alert_priya.created_at = now - timedelta(hours=1)

    admin_note = create_notification(
        db,
        user_id=admin.id,
        type="system",
        title="Demo workspace seeded",
        message="Synthetic users, segments, reports, sensor windows, incidents and model-backed risk scores are ready. Use Admin to inspect the ML registry or reset demo data.",
        severity="info",
    )
    admin_note.status = "read"
    admin_note.read_at = now - timedelta(minutes=5)
    admin_note.created_at = now - timedelta(hours=5)

    db.flush()
    count_after = db.scalar(select(func.count(Notification.id))) or 0
    return int(count_after - count_before)


def seed_if_empty() -> dict[str, Any] | None:
    """Seed the configured database when no users exist. Returns counts when seeding ran."""
    ensure_models_trained()
    db = SessionLocal()
    try:
        has_users = db.scalar(select(func.count(User.id))) or 0
        if has_users > 0:
            return None
        counts = seed_database(db)
        db.commit()
        return counts
    finally:
        db.close()


def initialize_database() -> dict[str, Any] | None:
    """Create tables (if needed) and seed demo data on first run."""
    init_db()
    return seed_if_empty()


def get_demo_accounts() -> list[dict[str, str]]:
    return [
        {
            "email": spec["email"],
            "password": spec["password"],
            "name": spec["name"],
            "role": spec["role"],
            "label": spec["label"],
        }
        for spec in DEMO_USERS
    ]
