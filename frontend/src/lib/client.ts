export interface UserOut {
  id: number
  email: string
  name: string
  role: 'user' | 'admin' | string
  is_active: boolean
  created_at: string
  last_login_at?: string | null
}

export interface SettingsOut {
  share_reports_anonymously: boolean
  sensor_monitoring_consent: boolean
  location_permission_ack: boolean
  notify_emergency_contacts: boolean
  data_retention_days: number
  demo_mode: boolean
  updated_at: string
}

export interface MeOut {
  user: UserOut
  settings: SettingsOut
}

export interface TokenOut {
  access_token: string
  token_type: string
  expires_in_minutes: number
  user: UserOut
}

export interface RiskFactorOut {
  key: string
  label: string
  raw_value: number
  normalized: number
  weight: number
  points: number
  evidence_count: number
  explanation: string
}

export interface MLContributionOut {
  feature: string
  label: string
  value: number
  logit_contribution: number
  direction: string
}

export interface RiskDetailOut {
  score: number
  level: string
  confidence: number
  heuristic_score: number
  ml_prior: number
  previous_score?: number | null
  trend: string
  factors: RiskFactorOut[]
  ml_details: {
    version?: string
    probability?: number
    logit?: number
    intercept?: number
    contributions?: MLContributionOut[]
    note?: string
    [key: string]: unknown
  }
  evidence: Record<string, unknown>
  summary: string
  methodology: string
  model_version: string
  computed_at: string
  disclaimer: string
}

export interface SegmentRiskOut {
  id: number
  code: string
  name: string
  road_type: string
  description?: string | null
  length_km: number
  speed_limit_kmh: number
  lanes: number
  surface_quality: number
  lighting_quality: number
  geometry: [number, number][]
  centroid_lat: number
  centroid_lon: number
  district: string
  source: string
  risk: RiskDetailOut
}

export interface SegmentListOut {
  items: SegmentRiskOut[]
  summary: {
    average_score?: number
    segment_count?: number
    rising_segments?: number
    falling_segments?: number
    by_level?: Record<string, number>
    [key: string]: unknown
  }
  generated_at: string
  methodology: string
  disclaimer: string
}

export interface HazardOut {
  id: number
  public_id: string
  type: string
  severity: string
  description?: string | null
  latitude?: number | null
  longitude?: number | null
  accuracy_m?: number | null
  location_text: string
  status: string
  corroboration_count: number
  segment_id?: number | null
  segment_name?: string | null
  source: string
  client_event_id?: string | null
  is_mine: boolean
  created_at: string
  updated_at: string
}

export interface HazardCreateOut {
  item: HazardOut
  duplicate: boolean
  risk_delta: number | null
  segment_risk: RiskDetailOut | null
}

export interface HazardListOut {
  items: HazardOut[]
  total: number
}

export interface NearMissOut {
  id: number
  public_id: string
  context: string
  involved_party: string
  severity: string
  perceived_speed_kmh?: number | null
  hour?: number | null
  lighting: string
  description?: string | null
  latitude?: number | null
  longitude?: number | null
  accuracy_m?: number | null
  location_text: string
  pattern?: string | null
  pattern_confidence?: number | null
  probabilities?: Record<string, number> | null
  key_factors?: string[] | null
  status: string
  segment_id?: number | null
  segment_name?: string | null
  source: string
  client_event_id?: string | null
  is_mine: boolean
  created_at: string
  updated_at: string
}

export interface NearMissClassifierOut {
  pattern: string
  pattern_label: string
  confidence: number
  probabilities: Record<string, number>
  key_factors: string[]
  model_version: string
  mode: string
  disclaimer: string
  [key: string]: unknown
}

export interface NearMissCreateOut {
  item: NearMissOut
  duplicate: boolean
  classifier: NearMissClassifierOut
}

export interface NearMissListOut {
  items: NearMissOut[]
  total: number
}

export interface SessionOut {
  session_id: string
  mode: string
  source: 'live' | 'simulation' | string
  status: string
  started_at: string
  ended_at?: string | null
  window_count: number
  anomaly_count: number
  event_count: number
  last_lat?: number | null
  last_lon?: number | null
}

export interface SessionListOut {
  items: SessionOut[]
  total: number
}

export interface SampleOut {
  t_ms: number
  ax: number
  ay: number
  az: number
  gx: number
  gy: number
  gz: number
}

export interface SensorEventOut {
  id: number
  public_id: string
  session_id?: string | null
  timestamp: string
  sample_count: number
  duration_ms: number
  features: Record<string, number | boolean | null>
  accel_peak_g: number
  gyro_peak_dps: number
  speed_kmh?: number | null
  prev_speed_kmh?: number | null
  speed_drop_kmh?: number | null
  latitude?: number | null
  longitude?: number | null
  gps_accuracy_m?: number | null
  gps_available: boolean
  location_source: string
  classification: string
  anomaly_score: number
  is_anomaly: boolean
  suspicion_score: number
  suspicion_level: string
  needs_confirmation: boolean
  explanation: {
    assessment?: {
      classification?: string
      classification_label?: string
      anomaly_related?: boolean
      suspicion_score?: number
      raw_model_probability?: number
      suspicion_level?: string
      needs_confirmation?: boolean
      auto_incident_eligible?: boolean
      confidence?: number
      inputs?: Record<string, number>
      contributions?: { feature: string; label: string; value: number; logit_contribution: number }[]
      reasons?: { type: string; text: string }[]
      applied_filters?: string[]
      deterministic_caps_applied?: boolean
      model_version?: string
      mode?: string
      thresholds?: Record<string, number>
      disclaimer?: string
    }
    motion_anomaly?: {
      anomaly_score?: number
      raw_anomaly_score?: number
      model_flagged?: boolean
      is_anomaly?: boolean
      model_version?: string
      mode?: string
    }
    corroboration_count?: number
    suppressed_by_recent_false_alarm?: boolean
    session_mode?: string
    location_source?: string
    disclaimer?: string
    [key: string]: unknown
  }
  incident_id?: number | null
  incident_public_id?: string | null
  user_feedback?: string | null
  source: string
  client_event_id?: string | null
  created_at: string
}

export interface SensorEventListOut {
  items: SensorEventOut[]
  total: number
}

export interface SensorAlertOut {
  level: string
  title: string
  message: string
  requires_confirmation: boolean
  incident_public_id?: string | null
  call_emergency_number: string
}

export interface SensorIngestOut {
  event: SensorEventOut
  incident: IncidentOut | null
  alert: SensorAlertOut | null
  duplicate: boolean
}

export interface WindowTemplateOut {
  kind: string
  mode?: string
  samples: SampleOut[]
  speed_kmh: number
  prev_speed_kmh: number
  post_immobility_s: number | null
  expected_drop_kmh: number
  seed: number
  note: string
  disclaimer: string
}

export interface IncidentEventOut {
  id: number
  at: string
  actor: string
  event_type: string
  note: string
  meta?: Record<string, unknown> | null
}

export interface AssignmentOut {
  id: number
  status: string
  eta_minutes?: number | null
  distance_km?: number | null
  note: string
  assigned_at: string
  updated_at: string
  responder_id: number
  responder_name: string
  responder_kind: string
  responder_phone: string
  is_simulated: boolean
}

export interface IncidentOut {
  id: number
  public_id: string
  status: string
  priority: string
  suspicion_score?: number | null
  confidence?: number | null
  trigger: string
  mode?: string | null
  latitude?: number | null
  longitude?: number | null
  accuracy_m?: number | null
  location_source: string
  location_text: string
  description: string
  is_simulation: boolean
  false_alarm: boolean
  confirmation_required: boolean
  confirmation_deadline?: string | null
  confirmation_overdue: boolean
  confirmed_at?: string | null
  escalated_at?: string | null
  resolved_at?: string | null
  cancelled_at?: string | null
  created_at: string
  updated_at: string
  events: IncidentEventOut[]
  assignments: AssignmentOut[]
  sensor_event_public_id?: string | null
}

export interface IncidentListOut {
  items: IncidentOut[]
  total: number
  scope: string
}

export interface IncidentMapPointOut {
  public_id: string
  status: string
  priority: string
  lat: number
  lon: number
  created_at: string
  note: string
}

export interface IncidentMapOut {
  items: IncidentMapPointOut[]
  total: number
  disclaimer: string
}

export interface NotificationOut {
  id: number
  type: string
  title: string
  message: string
  severity: string
  channel: string
  status: string
  incident_id?: number | null
  created_at: string
  read_at?: string | null
}

export interface NotificationListOut {
  items: NotificationOut[]
  unread: number
  total: number
}

export interface ContactOut {
  id: number
  name: string
  phone: string
  relation: string
  notify_on_incident: boolean
  created_at: string
}

export interface HotspotOut {
  cluster_id: string
  centroid_lat: number
  centroid_lon: number
  radius_m: number
  report_count: number
  hazard_count: number
  near_miss_count: number
  dominant_type: string
  types: Record<string, number>
  severity: Record<string, number>
  risk_score: number
  level: string
  confidence: number
  first_reported?: string | null
  last_reported?: string | null
  label: string
  disclaimer: string
}

export interface HotspotListOut {
  items: HotspotOut[]
  generated_at: string
  params: Record<string, unknown>
  disclaimer: string
}

export interface ForecastOut {
  scope: string
  segment_id?: number | null
  code?: string | null
  name?: string | null
  generated_at: string
  current_score: number
  current_level: string
  horizon_days: number
  trend_per_day: number
  trend_direction: string
  history: { date: string; score: number }[]
  forecast: { date: string; predicted: number; lower: number; upper: number }[]
  method: string
  confidence: number
  r2?: number | null
  residual_std?: number | null
  disclaimer: string
}

export interface DemoScenarioInfo {
  id: string
  layer: string
  title: string
  description: string
  steps: string[]
}

export interface DemoAccountsOut {
  accounts: { email: string; password: string; name: string; role: string; label: string }[]
  notice: string
}

export interface DemoRunOut {
  scenario_id: string
  title: string
  summary: string
  steps: string[]
  data: Record<string, any>
}

export interface AuditLogOut {
  id: number
  user_id?: number | null
  actor: string
  action: string
  entity_type: string
  entity_id: string
  detail: string
  created_at: string
}

export interface AuditListOut {
  items: AuditLogOut[]
  total: number
}

const TOKEN_KEY = 'roadguard.token'

export class ApiError extends Error {
  status: number
  detail: string

  constructor(status: number, detail: string) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

export function getToken(): string | null {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {}
}

function detailFromPayload(payload: unknown, fallback: string): string {
  if (typeof payload === 'string' && payload.trim()) return payload
  if (payload && typeof payload === 'object') {
    const record = payload as Record<string, unknown>
    const detail = record.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (item && typeof item === 'object') {
            const entry = item as { msg?: string; loc?: unknown[] }
            const loc = Array.isArray(entry.loc) ? entry.loc.filter((part) => part !== 'body').join('.') : ''
            const msg = entry.msg ?? 'Invalid value'
            return loc ? `${loc}: ${msg}` : msg
          }
          return String(item)
        })
        .join('; ')
    }
    if (typeof record.message === 'string') return record.message
  }
  return fallback
}

interface RequestOptions {
  method?: string
  body?: unknown
  auth?: boolean
  signal?: AbortSignal
}

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, auth = true, signal } = options
  const headers: Record<string, string> = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (auth) {
    const token = getToken()
    if (token) headers.Authorization = `Bearer ${token}`
  }
  let response: Response
  try {
    response = await fetch(path, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal,
    })
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(0, 'Network unavailable. Check your connection and try again.')
  }
  if (response.status === 401 && auth) {
    window.dispatchEvent(new CustomEvent('roadguard:unauthorized'))
  }
  if (!response.ok) {
    let payload: unknown = null
    const text = await response.text()
    try {
      payload = text ? JSON.parse(text) : null
    } catch {
      payload = text
    }
    throw new ApiError(response.status, detailFromPayload(payload, `Request failed (${response.status})`))
  }
  if (response.status === 204) return undefined as T
  const text = await response.text()
  if (!text) return undefined as T
  return JSON.parse(text) as T
}

export const api = {
  get: <T>(path: string, signal?: AbortSignal) => request<T>(path, { signal }),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body }),
  patch: <T>(path: string, body?: unknown) => request<T>(path, { method: 'PATCH', body }),
  delete: <T>(path: string, body?: unknown) => request<T>(path, { method: 'DELETE', body }),
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.detail
  if (error instanceof Error) return error.message
  return 'Something went wrong'
}

export async function apiDownload(path: string, fallbackName: string): Promise<void> {
  const headers: Record<string, string> = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let response: Response
  try {
    response = await fetch(path, { headers })
  } catch {
    throw new ApiError(0, 'Network unavailable. Check your connection and try again.')
  }
  if (!response.ok) {
    const text = await response.text()
    let payload: unknown = null
    try {
      payload = JSON.parse(text)
    } catch {
      payload = text
    }
    throw new ApiError(response.status, detailFromPayload(payload, `Download failed (${response.status})`))
  }
  const disposition = response.headers.get('Content-Disposition') ?? ''
  const match = /filename="?([^";]+)"?/i.exec(disposition)
  const filename = match?.[1] ?? fallbackName
  const blob = await response.blob()
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

export function buildQuery(params: Record<string, string | number | boolean | null | undefined>): string {
  const entries = Object.entries(params).filter(([, value]) => value !== undefined && value !== null && value !== '')
  if (!entries.length) return ''
  return `?${entries.map(([key, value]) => `${encodeURIComponent(key)}=${encodeURIComponent(String(value))}`).join('&')}`
}
