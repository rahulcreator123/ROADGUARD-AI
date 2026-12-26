from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
PHONE_RE = re.compile(r"^[0-9+\-\s()]{6,20}$")

HazardType = Literal[
    "pothole",
    "damaged_road",
    "streetlight",
    "obstruction",
    "unsafe_crossing",
    "waterlogging",
    "speed_risk",
    "other",
]
Severity = Literal["low", "medium", "high"]
ReportStatus = Literal["reported", "verified", "rejected", "resolved"]
NearMissContext = Literal[
    "pedestrian_crossing",
    "junction",
    "curve",
    "school_zone",
    "highway_merge",
    "rural_road",
    "market_street",
]
InvolvedParty = Literal["two_wheeler", "pedestrian", "cyclist", "car", "bus_truck", "unknown"]
Lighting = Literal["daylight", "dusk", "night", "low_visibility"]
TravelMode = Literal["two_wheeler", "pedestrian", "bicycle", "car"]
Priority = Literal["P1", "P2", "P3", "P4"]


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Auth & users
# ---------------------------------------------------------------------------


class RegisterIn(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    name: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=8, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("Enter a valid email address")
        return v

    @field_validator("name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = " ".join(v.strip().split())
        if len(v) < 2:
            raise ValueError("Name is too short")
        return v

    @field_validator("password")
    @classmethod
    def _password(cls, v: str) -> str:
        if not re.search(r"[A-Za-z]", v) or not re.search(r"\d", v):
            raise ValueError("Password must include at least one letter and one number")
        return v


class LoginIn(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        return v.strip().lower()


class UserOut(ORMModel):
    id: int
    email: str
    name: str
    role: str
    is_active: bool
    created_at: datetime
    last_login_at: datetime | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int
    user: UserOut


class SettingsOut(ORMModel):
    share_reports_anonymously: bool
    sensor_monitoring_consent: bool
    location_permission_ack: bool
    notify_emergency_contacts: bool
    data_retention_days: int
    demo_mode: bool
    updated_at: datetime


class SettingsUpdateIn(BaseModel):
    share_reports_anonymously: bool | None = None
    sensor_monitoring_consent: bool | None = None
    location_permission_ack: bool | None = None
    notify_emergency_contacts: bool | None = None
    data_retention_days: int | None = Field(default=None, ge=7, le=3650)
    demo_mode: bool | None = None


class MeOut(BaseModel):
    user: UserOut
    settings: SettingsOut


class ProfileUpdateIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)


class ContactIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    phone: str = Field(min_length=6, max_length=20)
    relation: str = Field(default="Family", min_length=2, max_length=40)
    notify_on_incident: bool = True

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        v = v.strip()
        if not PHONE_RE.match(v):
            raise ValueError("Enter a valid phone number (digits, spaces, +, - only)")
        return v


class ContactOut(ORMModel):
    id: int
    name: str
    phone: str
    relation: str
    notify_on_incident: bool
    created_at: datetime


class DeleteAccountIn(BaseModel):
    password: str = Field(min_length=1, max_length=128)


# ---------------------------------------------------------------------------
# Risk & segments
# ---------------------------------------------------------------------------


class RiskFactorOut(BaseModel):
    key: str
    label: str
    raw_value: float
    normalized: float
    weight: float
    points: float
    evidence_count: int
    explanation: str


class MLContributionOut(BaseModel):
    feature: str
    label: str
    value: float
    logit_contribution: float
    direction: str


class RiskDetailOut(BaseModel):
    score: float
    level: str
    confidence: float
    heuristic_score: float
    ml_prior: float
    previous_score: float | None = None
    trend: str
    factors: list[RiskFactorOut]
    ml_details: dict[str, Any]
    evidence: dict[str, Any]
    summary: str
    methodology: str
    model_version: str
    computed_at: datetime
    disclaimer: str = "Composite risk index on a 0-100 scale, not a validated crash probability."


class SegmentRiskOut(BaseModel):
    id: int
    code: str
    name: str
    road_type: str
    description: str | None = None
    length_km: float
    speed_limit_kmh: int
    lanes: int
    surface_quality: float
    lighting_quality: float
    geometry: list[list[float]]
    centroid_lat: float
    centroid_lon: float
    district: str
    source: str
    risk: RiskDetailOut


class SegmentListOut(BaseModel):
    items: list[SegmentRiskOut]
    summary: dict[str, Any]
    generated_at: datetime
    methodology: str
    disclaimer: str


class HistoryPointOut(BaseModel):
    date: str
    score: float


class ForecastPointOut(BaseModel):
    date: str
    predicted: float
    lower: float
    upper: float


class ForecastOut(BaseModel):
    scope: str
    segment_id: int | None = None
    code: str | None = None
    name: str | None = None
    generated_at: datetime
    current_score: float
    current_level: str
    horizon_days: int
    trend_per_day: float
    trend_direction: str
    history: list[HistoryPointOut]
    forecast: list[ForecastPointOut]
    method: str
    confidence: float
    r2: float | None = None
    residual_std: float | None = None
    disclaimer: str


class HotspotOut(BaseModel):
    cluster_id: str
    centroid_lat: float
    centroid_lon: float
    radius_m: float
    report_count: int
    hazard_count: int
    near_miss_count: int
    dominant_type: str
    types: dict[str, int]
    severity: dict[str, int]
    risk_score: float
    level: str
    confidence: float
    first_reported: datetime | None = None
    last_reported: datetime | None = None
    label: str
    disclaimer: str


class HotspotListOut(BaseModel):
    items: list[HotspotOut]
    generated_at: datetime
    params: dict[str, Any]
    disclaimer: str


# ---------------------------------------------------------------------------
# Hazard reports & near-miss reports
# ---------------------------------------------------------------------------


class _GeoMixin(BaseModel):
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    accuracy_m: float | None = Field(default=None, ge=0, le=5000)

    @model_validator(mode="after")
    def _lat_lon_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        return self


class HazardCreateIn(_GeoMixin):
    type: HazardType
    severity: Severity = "medium"
    description: str | None = Field(default=None, max_length=600)
    location_text: str = Field(min_length=2, max_length=160)
    segment_id: int | None = None
    client_event_id: str | None = Field(default=None, min_length=6, max_length=64)


class HazardOut(ORMModel):
    id: int
    public_id: str
    type: str
    severity: str
    description: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    accuracy_m: float | None = None
    location_text: str
    status: str
    corroboration_count: int
    segment_id: int | None = None
    segment_name: str | None = None
    source: str
    client_event_id: str | None = None
    is_mine: bool = False
    created_at: datetime
    updated_at: datetime


class HazardCreateOut(BaseModel):
    item: HazardOut
    duplicate: bool = False
    risk_delta: float | None = None
    segment_risk: RiskDetailOut | None = None


class HazardListOut(BaseModel):
    items: list[HazardOut]
    total: int


class StatusUpdateIn(BaseModel):
    status: ReportStatus


class NearMissCreateIn(_GeoMixin):
    context: NearMissContext
    involved_party: InvolvedParty
    severity: Severity = "medium"
    perceived_speed_kmh: float | None = Field(default=None, ge=0, le=250)
    hour: int | None = Field(default=None, ge=0, le=23)
    lighting: Lighting = "daylight"
    description: str | None = Field(default=None, max_length=600)
    location_text: str = Field(min_length=2, max_length=160)
    segment_id: int | None = None
    client_event_id: str | None = Field(default=None, min_length=6, max_length=64)


class NearMissOut(ORMModel):
    id: int
    public_id: str
    context: str
    involved_party: str
    severity: str
    perceived_speed_kmh: float | None = None
    hour: int | None = None
    lighting: str
    description: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    accuracy_m: float | None = None
    location_text: str
    pattern: str | None = None
    pattern_confidence: float | None = None
    probabilities: dict[str, float] | None = None
    key_factors: list[str] | None = None
    status: str
    segment_id: int | None = None
    segment_name: str | None = None
    source: str
    client_event_id: str | None = None
    is_mine: bool = False
    created_at: datetime
    updated_at: datetime


class NearMissCreateOut(BaseModel):
    item: NearMissOut
    duplicate: bool = False
    classifier: dict[str, Any]


class NearMissListOut(BaseModel):
    items: list[NearMissOut]
    total: int


# ---------------------------------------------------------------------------
# Sensors
# ---------------------------------------------------------------------------


class SessionCreateIn(BaseModel):
    mode: TravelMode = "two_wheeler"
    source: Literal["live", "simulation"] = "live"


class SessionOut(ORMModel):
    session_id: str
    mode: str
    source: str
    status: str
    started_at: datetime
    ended_at: datetime | None = None
    window_count: int
    anomaly_count: int
    event_count: int
    last_lat: float | None = None
    last_lon: float | None = None


class SessionStopOut(BaseModel):
    session: SessionOut
    summary: dict[str, Any]


class SensorSampleIn(BaseModel):
    t_ms: int = Field(ge=0, le=15000)
    ax: float = Field(ge=-200, le=200)
    ay: float = Field(ge=-200, le=200)
    az: float = Field(ge=-200, le=200)
    gx: float = Field(default=0, ge=-4000, le=4000)
    gy: float = Field(default=0, ge=-4000, le=4000)
    gz: float = Field(default=0, ge=-4000, le=4000)


class SensorWindowIn(BaseModel):
    session_id: str = Field(min_length=6, max_length=40)
    client_event_id: str | None = Field(default=None, min_length=6, max_length=64)
    timestamp: datetime | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    gps_accuracy_m: float | None = Field(default=None, ge=0, le=5000)
    speed_kmh: float | None = Field(default=None, ge=0, le=300)
    prev_speed_kmh: float | None = Field(default=None, ge=0, le=300)
    post_immobility_s: float | None = Field(default=None, ge=0, le=600)
    samples: list[SensorSampleIn] = Field(min_length=8, max_length=600)
    source: Literal["live", "simulation"] = "live"
    note: str | None = Field(default=None, max_length=120)

    @model_validator(mode="after")
    def _geo_pair(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be provided together")
        return self


class SensorEventOut(ORMModel):
    id: int
    public_id: str
    session_id: str | None = None
    timestamp: datetime
    sample_count: int
    duration_ms: int
    features: dict[str, Any]
    accel_peak_g: float
    gyro_peak_dps: float
    speed_kmh: float | None = None
    prev_speed_kmh: float | None = None
    speed_drop_kmh: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    gps_accuracy_m: float | None = None
    gps_available: bool
    location_source: str
    classification: str
    anomaly_score: float
    is_anomaly: bool
    suspicion_score: float
    suspicion_level: str
    needs_confirmation: bool
    explanation: dict[str, Any]
    incident_id: int | None = None
    incident_public_id: str | None = None
    user_feedback: str | None = None
    source: str
    client_event_id: str | None = None
    created_at: datetime


class SensorAlertOut(BaseModel):
    level: str
    title: str
    message: str
    requires_confirmation: bool
    incident_public_id: str | None = None
    call_emergency_number: str = "112"


class SensorIngestOut(BaseModel):
    event: SensorEventOut
    incident: "IncidentOut | None" = None
    alert: SensorAlertOut | None = None
    duplicate: bool = False


class SensorFeedbackIn(BaseModel):
    feedback: Literal["safe_false_alarm", "dismissed"]


class SensorEventListOut(BaseModel):
    items: list[SensorEventOut]
    total: int


class SessionListOut(BaseModel):
    items: list[SessionOut]
    total: int


# ---------------------------------------------------------------------------
# Incidents
# ---------------------------------------------------------------------------


class IncidentEventOut(ORMModel):
    id: int
    at: datetime
    actor: str
    event_type: str
    note: str
    meta: dict[str, Any] | None = None


class AssignmentOut(ORMModel):
    id: int
    status: str
    eta_minutes: float | None = None
    distance_km: float | None = None
    note: str
    assigned_at: datetime
    updated_at: datetime
    responder_id: int
    responder_name: str = ""
    responder_kind: str = ""
    responder_phone: str = ""
    is_simulated: bool = True


class IncidentOut(ORMModel):
    id: int
    public_id: str
    status: str
    priority: str
    suspicion_score: float | None = None
    confidence: float | None = None
    trigger: str
    mode: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    accuracy_m: float | None = None
    location_source: str
    location_text: str
    description: str
    is_simulation: bool
    false_alarm: bool
    confirmation_required: bool
    confirmation_deadline: datetime | None = None
    confirmation_overdue: bool = False
    confirmed_at: datetime | None = None
    escalated_at: datetime | None = None
    resolved_at: datetime | None = None
    cancelled_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    events: list[IncidentEventOut] = []
    assignments: list[AssignmentOut] = []
    sensor_event_public_id: str | None = None


class IncidentListOut(BaseModel):
    items: list[IncidentOut]
    total: int
    scope: str


class IncidentCreateIn(_GeoMixin):
    description: str = Field(min_length=3, max_length=600)
    location_text: str = Field(default="Location shared by user", min_length=2, max_length=160)
    mode: TravelMode | None = None
    priority: Priority | None = None
    sensor_event_id: str | None = None
    confirmation_timeout_s: int = Field(default=60, ge=5, le=600)


class IncidentNoteIn(BaseModel):
    note: str | None = Field(default=None, max_length=300)


class EscalateIn(BaseModel):
    reason: Literal["operator", "confirmation_timeout"] = "operator"
    note: str | None = Field(default=None, max_length=300)


class AssignmentAdvanceIn(BaseModel):
    status: Literal["accepted", "en_route", "on_scene", "completed", "unavailable"]
    note: str | None = Field(default=None, max_length=240)


class IncidentMapPointOut(BaseModel):
    public_id: str
    status: str
    priority: str
    lat: float
    lon: float
    created_at: datetime
    note: str = "Approximate location (privacy-rounded to ~110 m)"


class IncidentMapOut(BaseModel):
    items: list[IncidentMapPointOut]
    total: int
    disclaimer: str


# ---------------------------------------------------------------------------
# Notifications, admin, demo
# ---------------------------------------------------------------------------


class NotificationOut(ORMModel):
    id: int
    type: str
    title: str
    message: str
    severity: str
    channel: str
    status: str
    incident_id: int | None = None
    created_at: datetime
    read_at: datetime | None = None


class NotificationListOut(BaseModel):
    items: list[NotificationOut]
    unread: int
    total: int


class AdminUserUpdateIn(BaseModel):
    role: Literal["user", "admin"] | None = None
    is_active: bool | None = None


class AdminUserListOut(BaseModel):
    items: list[UserOut]
    total: int


class AuditLogOut(ORMModel):
    id: int
    user_id: int | None = None
    actor: str
    action: str
    entity_type: str
    entity_id: str
    detail: str
    created_at: datetime


class AuditListOut(BaseModel):
    items: list[AuditLogOut]
    total: int


class DemoScenarioInfo(BaseModel):
    id: str
    layer: str
    title: str
    description: str
    steps: list[str]


class DemoRunOut(BaseModel):
    scenario_id: str
    title: str
    summary: str
    steps: list[str]
    data: dict[str, Any]


class MessageOut(BaseModel):
    detail: str
    ok: bool = True
    meta: dict[str, Any] | None = None


SensorIngestOut.model_rebuild()
