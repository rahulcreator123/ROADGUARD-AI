export const HAZARD_TYPES = [
  { value: 'pothole', label: 'Pothole' },
  { value: 'damaged_road', label: 'Damaged road' },
  { value: 'streetlight', label: 'Streetlight / poor visibility' },
  { value: 'obstruction', label: 'Obstruction on road' },
  { value: 'unsafe_crossing', label: 'Unsafe crossing' },
  { value: 'waterlogging', label: 'Waterlogging' },
  { value: 'speed_risk', label: 'Speeding risk' },
  { value: 'other', label: 'Other' },
] as const

export const HAZARD_TYPE_LABELS: Record<string, string> = Object.fromEntries(
  HAZARD_TYPES.map((t) => [t.value, t.label]),
)

export const NEAR_MISS_CONTEXTS = [
  { value: 'pedestrian_crossing', label: 'Pedestrian crossing' },
  { value: 'junction', label: 'Junction' },
  { value: 'curve', label: 'Curve / flyover ramp' },
  { value: 'school_zone', label: 'School zone' },
  { value: 'highway_merge', label: 'Highway merge' },
  { value: 'rural_road', label: 'Rural road' },
  { value: 'market_street', label: 'Market street' },
] as const

export const NEAR_MISS_CONTEXT_LABELS: Record<string, string> = Object.fromEntries(
  NEAR_MISS_CONTEXTS.map((t) => [t.value, t.label]),
)

export const INVOLVED_PARTIES = [
  { value: 'two_wheeler', label: 'Two-wheeler' },
  { value: 'pedestrian', label: 'Pedestrian' },
  { value: 'cyclist', label: 'Cyclist' },
  { value: 'car', label: 'Car' },
  { value: 'bus_truck', label: 'Bus / truck' },
  { value: 'unknown', label: 'Unknown' },
] as const

export const INVOLVED_PARTY_LABELS: Record<string, string> = Object.fromEntries(
  INVOLVED_PARTIES.map((t) => [t.value, t.label]),
)

export const LIGHTING_OPTIONS = [
  { value: 'daylight', label: 'Daylight' },
  { value: 'dusk', label: 'Dusk / dawn' },
  { value: 'night', label: 'Night (lit)' },
  { value: 'low_visibility', label: 'Low visibility' },
] as const

export const LIGHTING_LABELS: Record<string, string> = Object.fromEntries(
  LIGHTING_OPTIONS.map((t) => [t.value, t.label]),
)

export const TRAVEL_MODES = [
  { value: 'two_wheeler', label: 'Two-wheeler' },
  { value: 'pedestrian', label: 'Pedestrian' },
  { value: 'bicycle', label: 'Bicycle' },
  { value: 'car', label: 'Car' },
] as const

export const TRAVEL_MODE_LABELS: Record<string, string> = Object.fromEntries(
  TRAVEL_MODES.map((t) => [t.value, t.label]),
)

export const SEVERITIES = [
  { value: 'low', label: 'Low' },
  { value: 'medium', label: 'Medium' },
  { value: 'high', label: 'High' },
] as const

export const SEVERITY_LABELS: Record<string, string> = { low: 'Low', medium: 'Medium', high: 'High' }

export const WINDOW_KINDS = [
  { value: 'normal', label: 'Normal ride', hint: 'Routine vibration' },
  { value: 'pothole_jolt', label: 'Pothole jolt', hint: 'Short vertical spike' },
  { value: 'hard_braking', label: 'Hard braking', hint: 'Forward deceleration' },
  { value: 'harsh_cornering', label: 'Harsh cornering', hint: 'Lean + lateral g' },
  { value: 'unusual_motion', label: 'Unusual motion', hint: 'Needs confirmation only' },
  { value: 'crash_impact', label: 'Crash-like impact', hint: 'High impact + immobility' },
  { value: 'device_drop', label: 'Device drop', hint: 'Phone fell from mount' },
] as const

export const CLASSIFICATION_LABELS: Record<string, string> = {
  normal: 'Normal riding',
  pothole_jolt: 'Pothole jolt',
  hard_braking: 'Hard braking',
  harsh_cornering: 'Harsh cornering',
  device_drop: 'Device drop',
  impact_possible: 'Possible impact',
  impact_strong: 'Strong impact-like motion',
}

export const PATTERN_LABELS: Record<string, string> = {
  pedestrian_conflict: 'Pedestrian conflict',
  junction_conflict: 'Junction conflict',
  speeding_conflict: 'Speeding conflict',
  rural_curve_conflict: 'Rural / curve conflict',
  mixed_traffic_conflict: 'Mixed-traffic conflict',
}

export const INCIDENT_STATUS_LABELS: Record<string, string> = {
  awaiting_confirmation: 'Awaiting confirmation',
  confirmed: 'Confirmed — ready to dispatch',
  escalated_simulated: 'Simulated dispatch active',
  resolved: 'Resolved',
  cancelled_false_alarm: 'Cancelled — false alarm',
}

export const PRIORITY_LABELS: Record<string, string> = {
  P1: 'P1 · Critical',
  P2: 'P2 · Serious',
  P3: 'P3 · Moderate',
  P4: 'P4 · Low',
}

export const REPORT_STATUS_LABELS: Record<string, string> = {
  reported: 'Reported',
  verified: 'Verified',
  rejected: 'Rejected',
  resolved: 'Resolved',
}

export const TRIGGER_LABELS: Record<string, string> = {
  manual: 'Manual report',
  sensor_fusion: 'Sensor fusion (auto)',
  sensor_event_manual: 'Sensor event + manual report',
}

export const ASSIGNMENT_STATUS_LABELS: Record<string, string> = {
  notified: 'Notified',
  accepted: 'Accepted',
  en_route: 'En route',
  on_scene: 'On scene',
  completed: 'Completed',
  unavailable: 'Unavailable',
}

export const EVENT_TYPE_LABELS: Record<string, string> = {
  incident_created: 'Incident created',
  sensor_evidence: 'Sensor evidence',
  confirmed: 'Human confirmed',
  cancelled_false_alarm: 'Cancelled — false alarm',
  escalated_simulated: 'Simulated dispatch started',
  simulated_dispatch_started: 'Simulated units assigned',
  contact_notified_simulated: 'Emergency contact notified (simulated)',
  assignment_updated: 'Responder status updated',
  resolved: 'Resolved',
}

export const LEVEL_LABELS: Record<string, string> = {
  low: 'Low',
  moderate: 'Moderate',
  high: 'High',
  critical: 'Critical',
}

const RISK_COLOR: Record<string, string> = {
  low: '#34d399',
  moderate: '#fbbf24',
  high: '#fb923c',
  critical: '#f87171',
}

export function riskColor(level: string): string {
  return RISK_COLOR[level] ?? '#94a3b8'
}

export function scoreLevel(score: number): 'low' | 'moderate' | 'high' | 'critical' {
  if (score >= 75) return 'critical'
  if (score >= 50) return 'high'
  if (score >= 25) return 'moderate'
  return 'low'
}
export function parseApiDate(value?: string | null): Date | null {
  if (!value) return null
  const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/.test(value)
  const date = new Date(hasZone ? value : `${value}Z`)
  return Number.isNaN(date.getTime()) ? null : date
}

export function fmtDateTime(value?: string | null): string {
  const date = parseApiDate(value)
  if (!date) return '—'
  return date.toLocaleString(undefined, { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function fmtDate(value?: string | null): string {
  const date = parseApiDate(value)
  if (!date) return '—'
  return date.toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' })
}

export function fmtTime(value?: string | null): string {
  const date = parseApiDate(value)
  if (!date) return '—'
  return date.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export function timeAgo(value?: string | null): string {
  const date = parseApiDate(value)
  if (!date) return '—'
  const seconds = Math.max(0, Math.round((Date.now() - date.getTime()) / 1000))
  if (seconds < 45) return 'just now'
  const minutes = Math.round(seconds / 60)
  if (minutes < 60) return `${minutes}m ago`
  const hours = Math.round(minutes / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.round(hours / 24)
  if (days < 30) return `${days}d ago`
  return fmtDate(value)
}

export function pct(value?: number | null, digits = 0): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return `${(value * 100).toFixed(digits)}%`
}

export function round1(value?: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return '—'
  return value.toFixed(1)
}

export function reportStatusTone(status: string): 'success' | 'info' | 'danger' | 'neutral' {
  if (status === 'verified') return 'success'
  if (status === 'reported') return 'info'
  if (status === 'rejected') return 'danger'
  return 'neutral'
}

export function incidentStatusTone(status: string): 'danger' | 'warn' | 'success' | 'neutral' {
  if (status === 'escalated_simulated') return 'danger'
  if (status === 'awaiting_confirmation' || status === 'confirmed') return 'warn'
  if (status === 'resolved') return 'success'
  return 'neutral'
}

export function severityTone(severity: string): 'success' | 'warn' | 'danger' | 'info' | 'neutral' {
  if (severity === 'critical' || severity === 'high') return 'danger'
  if (severity === 'moderate' || severity === 'medium' || severity === 'warning') return 'warn'
  if (severity === 'low' || severity === 'info') return 'info'
  return 'neutral'
}

export function titleCase(value: string): string {
  return value
    .replace(/_/g, ' ')
    .replace(/\b\w/g, (c) => c.toUpperCase())
}

export function fmtCoord(lat?: number | null, lon?: number | null): string {
  if (lat === null || lat === undefined || lon === null || lon === undefined) return 'Location unavailable'
  return `${lat.toFixed(5)}, ${lon.toFixed(5)}`
}

export function newClientEventId(prefix = 'evt'): string {
  const random =
    typeof crypto !== 'undefined' && 'randomUUID' in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
  return `${prefix}-${random}`.slice(0, 64)
}

export function safeJson<T>(raw: string | null, fallback: T): T {
  if (!raw) return fallback
  try {
    return JSON.parse(raw) as T
  } catch {
    return fallback
  }
}

export function extractErrorDetail(payload: unknown): string {
  if (typeof payload === 'string') return payload
  if (payload && typeof payload === 'object') {
    const record = payload as Record<string, unknown>
    const detail = record.detail
    if (typeof detail === 'string') return detail
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (item && typeof item === 'object' && 'msg' in item) {
            const entry = item as { msg?: string; loc?: unknown[] }
            const loc = Array.isArray(entry.loc) ? entry.loc.filter((part) => part !== 'body').join('.') : ''
            return loc ? `${loc}: ${entry.msg ?? 'invalid value'}` : (entry.msg ?? 'invalid value')
          }
          return String(item)
        })
        .join('; ')
    }
    if (typeof record.message === 'string') return record.message
  }
  return 'Request failed'
}
