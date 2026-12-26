import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useOffline } from '../context/OfflineContext'
import { useToast } from '../context/ToastContext'
import { ApiError, api, errorMessage, type HazardCreateOut, type HazardListOut, type SegmentListOut } from '../lib/client'
import {
  fmtDateTime,
  fmtCoord,
  HAZARD_TYPE_LABELS,
  HAZARD_TYPES,
  newClientEventId,
  REPORT_STATUS_LABELS,
  reportStatusTone,
  SEVERITIES,
  SEVERITY_LABELS,
  timeAgo,
} from '../lib/format'
import { Icon } from '../components/Icons'
import { Badge, Button, Card, EmptyState, ErrorBlock, Field, LoadingBlock, PageHeader } from '../components/ui'

interface HazardForm {
  type: string
  severity: string
  description: string
  location_text: string
  segment_id: string
  latitude: string
  longitude: string
  accuracy_m: string
}

const EMPTY_FORM: HazardForm = {
  type: 'pothole',
  severity: 'medium',
  description: '',
  location_text: '',
  segment_id: '',
  latitude: '',
  longitude: '',
  accuracy_m: '',
}

export function ReportPage() {
  const [searchParams] = useSearchParams()
  const { online, enqueue } = useOffline()
  const { notify } = useToast()
  const [form, setForm] = useState<HazardForm>(() => ({ ...EMPTY_FORM, segment_id: searchParams.get('segment') ?? '' }))
  const [segments, setSegments] = useState<SegmentListOut | null>(null)
  const [recent, setRecent] = useState<HazardListOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [geoBusy, setGeoBusy] = useState(false)
  const [geoNote, setGeoNote] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<HazardCreateOut | null>(null)
  const [queued, setQueued] = useState(false)
  const [clientEventId, setClientEventId] = useState(() => newClientEventId('hazard'))

  const load = useCallback(async () => {
    setError(null)
    try {
      const [seg, list] = await Promise.all([
        api.get<SegmentListOut>('/api/risk/segments'),
        api.get<HazardListOut>('/api/reports?limit=8&status=reported'),
      ])
      setSegments(seg)
      setRecent(list)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const update = <K extends keyof HazardForm>(key: K, value: HazardForm[K]) => {
    setForm((current) => ({ ...current, [key]: value }))
  }

  const useMyLocation = () => {
    if (!('geolocation' in navigator)) {
      setGeoNote('Geolocation is not available in this browser. Enter coordinates manually or use a nearby landmark.')
      return
    }
    setGeoBusy(true)
    setGeoNote(null)
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const { latitude, longitude, accuracy } = position.coords
        setForm((current) => {
          let segmentId = current.segment_id
          let matchedName = ''
          if (segments) {
            let best: { id: number; code: string; name: string; d: number } | null = null
            for (const segment of segments.items) {
              const d = (segment.centroid_lat - latitude) ** 2 + (segment.centroid_lon - longitude) ** 2
              if (!best || d < best.d) best = { id: segment.id, code: segment.code, name: segment.name, d }
            }
            if (best) {
              segmentId = String(best.id)
              matchedName = `${best.code} · ${best.name}`
            }
          }
          setGeoNote(
            matchedName
              ? `Location captured (±${Math.round(accuracy)} m). Nearest segment auto-selected: ${matchedName}.`
              : `Location captured (±${Math.round(accuracy)} m).`,
          )
          return {
            ...current,
            latitude: latitude.toFixed(6),
            longitude: longitude.toFixed(6),
            accuracy_m: String(Math.round(accuracy)),
            segment_id: segmentId,
          }
        })
        setGeoBusy(false)
      },
      (geoError) => {
        setGeoBusy(false)
        const messages: Record<number, string> = {
          1: 'Location permission denied. You can still type a landmark or coordinates manually.',
          2: 'Location unavailable right now. Try again or enter a landmark manually.',
          3: 'Location request timed out. Try again or enter a landmark manually.',
        }
        setGeoNote(messages[geoError.code] ?? 'Could not get your location.')
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 },
    )
  }

  const validate = (): string | null => {
    if (!form.type) return 'Choose a hazard type.'
    if (form.location_text.trim().length < 2) return 'Add a landmark or short location description (at least 2 characters).'
    if (form.description.length > 600) return 'Description must be 600 characters or fewer.'
    const hasLat = form.latitude.trim() !== ''
    const hasLon = form.longitude.trim() !== ''
    if (hasLat !== hasLon) return 'Enter both latitude and longitude, or leave both blank.'
    if (hasLat && hasLon) {
      const lat = Number(form.latitude)
      const lon = Number(form.longitude)
      if (!Number.isFinite(lat) || lat < -90 || lat > 90) return 'Latitude must be between -90 and 90.'
      if (!Number.isFinite(lon) || lon < -180 || lon > 180) return 'Longitude must be between -180 and 180.'
    }
    if (form.accuracy_m.trim() !== '') {
      const acc = Number(form.accuracy_m)
      if (!hasLat) return 'GPS accuracy is only used together with coordinates.'
      if (!Number.isFinite(acc) || acc < 0 || acc > 5000) return 'GPS accuracy must be between 0 and 5000 metres.'
    }
    return null
  }

  const buildPayload = () => {
    const payload: Record<string, unknown> = {
      type: form.type,
      severity: form.severity,
      description: form.description.trim() || null,
      location_text: form.location_text.trim(),
      segment_id: form.segment_id ? Number(form.segment_id) : null,
      client_event_id: clientEventId,
    }
    if (form.latitude.trim() !== '' && form.longitude.trim() !== '') {
      payload.latitude = Number(form.latitude)
      payload.longitude = Number(form.longitude)
      if (form.accuracy_m.trim() !== '') payload.accuracy_m = Number(form.accuracy_m)
    }
    return payload
  }

  const resetForm = () => {
    setForm({ ...EMPTY_FORM })
    setClientEventId(newClientEventId('hazard'))
  }

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    setFormError(null)
    const validation = validate()
    if (validation) {
      setFormError(validation)
      return
    }
    const payload = buildPayload()
    setBusy(true)
    setQueued(false)
    if (!online) {
      enqueue({
        kind: 'hazard',
        label: `${HAZARD_TYPE_LABELS[form.type] ?? form.type} · ${form.location_text.trim().slice(0, 48)}`,
        path: '/api/reports',
        payload,
      })
      setResult(null)
      setQueued(true)
      notify('Offline — hazard saved to this device and queued for sync.', 'info')
      resetForm()
      setBusy(false)
      return
    }
    try {
      const data = await api.post<HazardCreateOut>('/api/reports', payload)
      setResult(data)
      notify(data.duplicate ? 'This report was already received — showing the stored copy.' : `Hazard ${data.item.public_id} reported. Thank you for protecting your community.`, 'success')
      resetForm()
      void load()
    } catch (err) {
      if (err instanceof ApiError && err.status === 0) {
        enqueue({
          kind: 'hazard',
          label: `${HAZARD_TYPE_LABELS[form.type] ?? form.type} · ${form.location_text.trim().slice(0, 48)}`,
          path: '/api/reports',
          payload,
        })
        setQueued(true)
        setResult(null)
        resetForm()
        notify('Network dropped — hazard saved to this device and queued for sync.', 'warn')
      } else {
        setFormError(errorMessage(err))
      }
    } finally {
      setBusy(false)
    }
  }

  const delta = result?.risk_delta ?? null
  const resultSegmentCode = result?.item.segment_id ? segments?.items.find((s) => s.id === result.item.segment_id)?.code ?? '' : ''

  return (
    <div className="page">
      <PageHeader
        eyebrow="Community reporting"
        title="Report a road hazard"
        subtitle="Potholes, broken streetlights, unsafe crossings and more. Reports are corroborated by the community and feed into the segment's risk score."
      />

      {loading && !segments ? (
        <LoadingBlock />
      ) : error && !segments ? (
        <ErrorBlock message={error} onRetry={() => void load()} />
      ) : (
        <div className="layout-split">
          <Card title="Hazard details" subtitle="All submissions are timestamped and tracked with a public ID.">
            <form className="stack" onSubmit={submit} noValidate>
              <div className="form-grid">
                <Field label="Hazard type" htmlFor="hazard-type" required>
                  <select id="hazard-type" className="select" value={form.type} onChange={(e) => update('type', e.target.value)}>
                    {HAZARD_TYPES.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Severity" htmlFor="hazard-severity" required>
                  <select id="hazard-severity" className="select" value={form.severity} onChange={(e) => update('severity', e.target.value)}>
                    {SEVERITIES.map((option) => (
                      <option key={option.value} value={option.value}>
                        {SEVERITY_LABELS[option.value]}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>

              <Field label="Landmark / location description" htmlFor="hazard-location" required hint="Example: Opposite Guindy metro exit, southbound service lane.">
                <input
                  id="hazard-location"
                  className="input"
                  type="text"
                  value={form.location_text}
                  onChange={(e) => update('location_text', e.target.value)}
                  placeholder="Where is it? Use a landmark everyone can recognise"
                  maxLength={160}
                />
              </Field>

              <Field label="Road segment (optional)" htmlFor="hazard-segment" hint="Linking a segment lets the report adjust its risk score immediately.">
                <select id="hazard-segment" className="select" value={form.segment_id} onChange={(e) => update('segment_id', e.target.value)}>
                  <option value="">Not sure / not on a listed segment</option>
                  {segments?.items.map((segment) => (
                    <option key={segment.id} value={segment.id}>
                      {segment.code} · {segment.name} ({segment.district})
                    </option>
                  ))}
                </select>
              </Field>

              <Field label="Description (optional)" htmlFor="hazard-description" hint={`${form.description.length}/600 characters`}>
                <textarea
                  id="hazard-description"
                  className="textarea"
                  rows={3}
                  value={form.description}
                  onChange={(e) => update('description', e.target.value)}
                  placeholder="Size of the pothole, water logging, whether two-wheelers swerve here…"
                  maxLength={600}
                />
              </Field>

              <div className="location-box">
                <div className="location-box-head">
                  <div>
                    <strong>GPS location (optional)</strong>
                    <span className="muted small"> Helps responders and map clustering. Requires your browser permission.</span>
                  </div>
                  <Button size="sm" variant="secondary" icon="target" loading={geoBusy} onClick={useMyLocation}>
                    Use my location
                  </Button>
                </div>
                {geoNote && <div className="geo-note">{geoNote}</div>}
                <div className="form-grid form-grid-3">
                  <Field label="Latitude" htmlFor="hazard-lat">
                    <input id="hazard-lat" className="input" inputMode="decimal" value={form.latitude} onChange={(e) => update('latitude', e.target.value)} placeholder="13.0067" />
                  </Field>
                  <Field label="Longitude" htmlFor="hazard-lon">
                    <input id="hazard-lon" className="input" inputMode="decimal" value={form.longitude} onChange={(e) => update('longitude', e.target.value)} placeholder="80.2575" />
                  </Field>
                  <Field label="Accuracy (m)" htmlFor="hazard-acc">
                    <input id="hazard-acc" className="input" inputMode="numeric" value={form.accuracy_m} onChange={(e) => update('accuracy_m', e.target.value)} placeholder="12" />
                  </Field>
                </div>
                <p className="muted small">If you leave coordinates blank, the report is still accepted without a map pin. Coordinates always stay optional.</p>
              </div>

              {formError && (
                <div className="form-error" role="alert">
                  <Icon name="alert" size={16} />
                  <span>{formError}</span>
                </div>
              )}

              <div className="form-actions">
                <Button type="submit" variant="primary" icon="plus" loading={busy}>
                  Submit hazard report
                </Button>
                <Button variant="ghost" onClick={resetForm} disabled={busy}>
                  Reset form
                </Button>
                {!online && <Badge tone="warn">Offline — will queue</Badge>}
              </div>
            </form>
          </Card>

          <div className="stack">
            {result && (
              <Card title="Report submitted" className="result-card">
                <div className="success-burst">
                  <span className="empty-icon success">
                    <Icon name="check" size={18} />
                  </span>
                  <div>
                    <strong>
                      {result.item.public_id} · {HAZARD_TYPE_LABELS[result.item.type] ?? result.item.type}
                    </strong>
                    <p className="muted small">
                      {result.duplicate
                        ? 'This client event was already stored, so no duplicate was created.'
                        : `${result.item.segment_name ?? 'Unlinked report'} · status ${REPORT_STATUS_LABELS[result.item.status] ?? result.item.status}`}
                    </p>
                  </div>
                </div>
                {result.segment_risk && (
                  <div className="risk-delta">
                    <div className="row between">
                      <span className="muted small">Segment risk after your report</span>
                      <Badge tone={result.segment_risk.level}>
                        {result.segment_risk.level} · {result.segment_risk.score.toFixed(1)}
                      </Badge>
                    </div>
                    <div className="delta-row">
                      <span className="delta-value">
                        {delta === null ? '—' : `${delta > 0 ? '+' : ''}${delta.toFixed(1)}`}
                      </span>
                      <span className="muted small">points vs previous score {result.segment_risk.previous_score !== null && result.segment_risk.previous_score !== undefined ? result.segment_risk.previous_score.toFixed(1) : '—'}</span>
                    </div>
                    <p className="muted small">{result.segment_risk.disclaimer}</p>
                    <Link to={resultSegmentCode ? `/map?segment=${resultSegmentCode}` : '/map'} className="btn btn-secondary btn-sm">
                      View on risk map
                    </Link>
                  </div>
                )}
              </Card>
            )}

            {queued && (
              <Card title="Saved offline">
                <div className="success-burst">
                  <span className="empty-icon warn">
                    <Icon name="upload" size={18} />
                  </span>
                  <div>
                    <strong>Waiting in your offline queue</strong>
                    <p className="muted small">
                      This hazard is stored in this browser only. It uploads automatically when you reconnect, or use the queued chip in the top bar to sync manually.
                    </p>
                  </div>
                </div>
              </Card>
            )}

            <Card title="What happens next">
              <ol className="step-list">
                <li>
                  <strong>Community corroboration.</strong> Other riders can report the same hazard; corroboration and severity feed segment risk.
                </li>
                <li>
                  <strong>Explainable scoring.</strong> The linked segment is recomputed as <span className="mono">0.8 × heuristic + 0.2 × ML prior</span>. This is a composite index, not a validated crash probability.
                </li>
                <li>
                  <strong>Moderation.</strong> Admins can verify, resolve or reject reports; rejected reports are hidden from public lists.
                </li>
                <li>
                  <strong>Real emergency?</strong> A hazard report is not an emergency call. If someone is hurt, call <a href="tel:112">112</a> right away.
                </li>
              </ol>
            </Card>

            <Card title="Tips for a useful report">
              <ul className="tick-list">
                <li>Use a landmark that will still make sense at night and in rain.</li>
                <li>Link the road segment when you can so the risk score updates.</li>
                <li>Add GPS only if you are safely stopped — never while riding.</li>
                <li>Describe the danger to two-wheelers, not just the defect.</li>
              </ul>
            </Card>
          </div>
        </div>
      )}

      <Card
        title="Recently reported hazards"
        subtitle="Public list of active reports from the community."
        actions={
          <Button size="sm" variant="ghost" icon="refresh" onClick={() => void load()}>
            Refresh
          </Button>
        }
      >
        {recent && recent.items.length === 0 ? (
          <EmptyState icon="alert" title="No active reports yet" hint="Be the first to report a hazard in this demo workspace." />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Report</th>
                  <th>Type</th>
                  <th>Severity</th>
                  <th>Location</th>
                  <th>Segment</th>
                  <th>Status</th>
                  <th>When</th>
                </tr>
              </thead>
              <tbody>
                {recent?.items.map((item) => (
                  <tr key={item.public_id}>
                    <td className="mono small">{item.public_id}</td>
                    <td>{HAZARD_TYPE_LABELS[item.type] ?? item.type}</td>
                    <td>
                      <Badge tone={item.severity === 'high' ? 'danger' : item.severity === 'medium' ? 'warn' : 'info'}>{SEVERITY_LABELS[item.severity] ?? item.severity}</Badge>
                    </td>
                    <td>
                      {item.location_text}
                      {item.latitude !== null && item.latitude !== undefined && (
                        <div className="muted small mono">{fmtCoord(item.latitude, item.longitude)}</div>
                      )}
                    </td>
                    <td className="small">{item.segment_name ?? '—'}</td>
                    <td>
                      <Badge tone={reportStatusTone(item.status)}>{REPORT_STATUS_LABELS[item.status] ?? item.status}</Badge>
                      {item.corroboration_count > 0 && <div className="muted small">+{item.corroboration_count} corroborations</div>}
                    </td>
                    <td className="small" title={fmtDateTime(item.created_at)}>
                      {timeAgo(item.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  )
}
