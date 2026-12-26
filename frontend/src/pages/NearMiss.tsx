import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useOffline } from '../context/OfflineContext'
import { useToast } from '../context/ToastContext'
import { ApiError, api, errorMessage, type NearMissCreateOut, type NearMissListOut, type SegmentListOut } from '../lib/client'
import {
  fmtDateTime,
  INVOLVED_PARTIES,
  INVOLVED_PARTY_LABELS,
  LIGHTING_LABELS,
  LIGHTING_OPTIONS,
  NEAR_MISS_CONTEXT_LABELS,
  NEAR_MISS_CONTEXTS,
  newClientEventId,
  PATTERN_LABELS,
  pct,
  reportStatusTone,
  REPORT_STATUS_LABELS,
  SEVERITIES,
  SEVERITY_LABELS,
  timeAgo,
} from '../lib/format'
import { Icon } from '../components/Icons'
import { Badge, Button, Card, EmptyState, ErrorBlock, Field, LoadingBlock, Meter, PageHeader } from '../components/ui'

interface NearMissForm {
  context: string
  involved_party: string
  severity: string
  lighting: string
  perceived_speed_kmh: string
  hour: string
  description: string
  location_text: string
  segment_id: string
  latitude: string
  longitude: string
  accuracy_m: string
}

export function NearMissPage() {
  const [searchParams] = useSearchParams()
  const { online, enqueue } = useOffline()
  const { notify } = useToast()
  const currentHour = new Date().getHours()
  const [form, setForm] = useState<NearMissForm>(() => ({
    context: 'junction',
    involved_party: 'two_wheeler',
    severity: 'medium',
    lighting: 'daylight',
    perceived_speed_kmh: '40',
    hour: String(currentHour),
    description: '',
    location_text: '',
    segment_id: searchParams.get('segment') ?? '',
    latitude: '',
    longitude: '',
    accuracy_m: '',
  }))
  const [segments, setSegments] = useState<SegmentListOut | null>(null)
  const [recent, setRecent] = useState<NearMissListOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [formError, setFormError] = useState<string | null>(null)
  const [geoBusy, setGeoBusy] = useState(false)
  const [geoNote, setGeoNote] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [result, setResult] = useState<NearMissCreateOut | null>(null)
  const [queued, setQueued] = useState(false)
  const [clientEventId, setClientEventId] = useState(() => newClientEventId('nearmiss'))

  const load = useCallback(async () => {
    setError(null)
    try {
      const [seg, list] = await Promise.all([
        api.get<SegmentListOut>('/api/risk/segments'),
        api.get<NearMissListOut>('/api/near-miss?limit=8&status=reported'),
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

  const update = <K extends keyof NearMissForm>(key: K, value: NearMissForm[K]) => {
    setForm((current) => ({ ...current, [key]: value }))
  }

  const useMyLocation = () => {
    if (!('geolocation' in navigator)) {
      setGeoNote('Geolocation is not available in this browser. Enter coordinates manually or use a landmark.')
      return
    }
    setGeoBusy(true)
    setGeoNote(null)
    navigator.geolocation.getCurrentPosition(
      (position) => {
        const { latitude, longitude, accuracy } = position.coords
        let matchedId = ''
        let matchedName = ''
        if (segments) {
          let best: { id: number; code: string; name: string; d: number } | null = null
          for (const segment of segments.items) {
            const d = (segment.centroid_lat - latitude) ** 2 + (segment.centroid_lon - longitude) ** 2
            if (!best || d < best.d) best = { id: segment.id, code: segment.code, name: segment.name, d }
          }
          if (best) {
            matchedId = String(best.id)
            matchedName = `${best.code} · ${best.name}`
          }
        }
        setForm((current) => ({
          ...current,
          latitude: latitude.toFixed(6),
          longitude: longitude.toFixed(6),
          accuracy_m: String(Math.round(accuracy)),
          segment_id: matchedId || current.segment_id,
        }))
        setGeoNote(matchedName ? `Location captured (±${Math.round(accuracy)} m). Nearest segment: ${matchedName}.` : `Location captured (±${Math.round(accuracy)} m).`)
        setGeoBusy(false)
      },
      (geoError) => {
        setGeoBusy(false)
        const messages: Record<number, string> = {
          1: 'Location permission denied. You can still type a landmark or coordinates manually.',
          2: 'Location unavailable right now.',
          3: 'Location request timed out.',
        }
        setGeoNote(messages[geoError.code] ?? 'Could not get your location.')
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 },
    )
  }

  const validate = (): string | null => {
    if (form.location_text.trim().length < 2) return 'Add a landmark or short location description (at least 2 characters).'
    if (form.description.length > 600) return 'Description must be 600 characters or fewer.'
    if (form.perceived_speed_kmh.trim() !== '') {
      const speed = Number(form.perceived_speed_kmh)
      if (!Number.isFinite(speed) || speed < 0 || speed > 250) return 'Perceived speed must be between 0 and 250 km/h.'
    }
    if (form.hour.trim() !== '') {
      const hour = Number(form.hour)
      if (!Number.isInteger(hour) || hour < 0 || hour > 23) return 'Hour must be a whole number from 0 to 23.'
    }
    const hasLat = form.latitude.trim() !== ''
    const hasLon = form.longitude.trim() !== ''
    if (hasLat !== hasLon) return 'Enter both latitude and longitude, or leave both blank.'
    if (hasLat && hasLon) {
      const lat = Number(form.latitude)
      const lon = Number(form.longitude)
      if (!Number.isFinite(lat) || lat < -90 || lat > 90) return 'Latitude must be between -90 and 90.'
      if (!Number.isFinite(lon) || lon < -180 || lon > 180) return 'Longitude must be between -180 and 180.'
    }
    return null
  }

  const buildPayload = () => {
    const payload: Record<string, unknown> = {
      context: form.context,
      involved_party: form.involved_party,
      severity: form.severity,
      lighting: form.lighting,
      perceived_speed_kmh: form.perceived_speed_kmh.trim() === '' ? null : Number(form.perceived_speed_kmh),
      hour: form.hour.trim() === '' ? null : Number(form.hour),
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
    setForm((current) => ({
      ...current,
      description: '',
      location_text: '',
      latitude: '',
      longitude: '',
      accuracy_m: '',
      perceived_speed_kmh: '40',
      hour: String(new Date().getHours()),
    }))
    setClientEventId(newClientEventId('nearmiss'))
    setGeoNote(null)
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
    const label = `${NEAR_MISS_CONTEXT_LABELS[form.context] ?? form.context} · ${form.location_text.trim().slice(0, 44)}`
    setBusy(true)
    setQueued(false)
    if (!online) {
      enqueue({ kind: 'near_miss', label, path: '/api/near-miss', payload })
      setResult(null)
      setQueued(true)
      notify('Offline — near-miss saved to this device and queued for sync.', 'info')
      resetForm()
      setBusy(false)
      return
    }
    try {
      const data = await api.post<NearMissCreateOut>('/api/near-miss', payload)
      setResult(data)
      notify(
        data.duplicate
          ? 'This near-miss was already stored — showing the stored copy.'
          : `Near-miss ${data.item.public_id} logged. Pattern: ${data.classifier.pattern_label}.`,
        'success',
      )
      resetForm()
      void load()
    } catch (err) {
      if (err instanceof ApiError && err.status === 0) {
        enqueue({ kind: 'near_miss', label, path: '/api/near-miss', payload })
        setQueued(true)
        setResult(null)
        resetForm()
        notify('Network dropped — near-miss saved to this device and queued for sync.', 'warn')
      } else {
        setFormError(errorMessage(err))
      }
    } finally {
      setBusy(false)
    }
  }

  const probabilities = result
    ? Object.entries(result.classifier.probabilities ?? {}).sort((a, b) => b[1] - a[1])
    : []

  return (
    <div className="page">
      <PageHeader
        eyebrow="Community reporting · PREVENT"
        title="Near-miss journal"
        subtitle="A near-miss is a free lesson. Log what almost happened; a classifier maps it to a conflict pattern and strengthens the evidence behind segment risk."
      />

      {loading && !segments ? (
        <LoadingBlock />
      ) : error && !segments ? (
        <ErrorBlock message={error} onRetry={() => void load()} />
      ) : (
        <div className="layout-split">
          <Card title="Describe the near-miss" subtitle="No one was hurt — that is exactly why it is valuable to record.">
            <form className="stack" onSubmit={submit} noValidate>
              <div className="form-grid">
                <Field label="Where / context" htmlFor="nm-context" required>
                  <select id="nm-context" className="select" value={form.context} onChange={(e) => update('context', e.target.value)}>
                    {NEAR_MISS_CONTEXTS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Who was involved" htmlFor="nm-party" required>
                  <select id="nm-party" className="select" value={form.involved_party} onChange={(e) => update('involved_party', e.target.value)}>
                    {INVOLVED_PARTIES.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Severity if it had gone wrong" htmlFor="nm-severity" required>
                  <select id="nm-severity" className="select" value={form.severity} onChange={(e) => update('severity', e.target.value)}>
                    {SEVERITIES.map((option) => (
                      <option key={option.value} value={option.value}>
                        {SEVERITY_LABELS[option.value]}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Lighting" htmlFor="nm-lighting" required>
                  <select id="nm-lighting" className="select" value={form.lighting} onChange={(e) => update('lighting', e.target.value)}>
                    {LIGHTING_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {LIGHTING_LABELS[option.value]}
                      </option>
                    ))}
                  </select>
                </Field>
                <Field label="Perceived speed (km/h)" htmlFor="nm-speed" hint="Best guess of the other road user's speed">
                  <input id="nm-speed" className="input" inputMode="decimal" value={form.perceived_speed_kmh} onChange={(e) => update('perceived_speed_kmh', e.target.value)} placeholder="40" />
                </Field>
                <Field label="Hour of day (0–23)" htmlFor="nm-hour">
                  <input id="nm-hour" className="input" inputMode="numeric" value={form.hour} onChange={(e) => update('hour', e.target.value)} placeholder="18" />
                </Field>
              </div>

              <Field label="Landmark / location description" htmlFor="nm-location" required>
                <input
                  id="nm-location"
                  className="input"
                  type="text"
                  value={form.location_text}
                  onChange={(e) => update('location_text', e.target.value)}
                  placeholder="e.g. Velachery main road bus stop, near the median gap"
                  maxLength={160}
                />
              </Field>

              <Field label="Road segment (optional)" htmlFor="nm-segment" hint="Linking a segment lets the near-miss raise that segment's risk.">
                <select id="nm-segment" className="select" value={form.segment_id} onChange={(e) => update('segment_id', e.target.value)}>
                  <option value="">Not sure / not on a listed segment</option>
                  {segments?.items.map((segment) => (
                    <option key={segment.id} value={segment.id}>
                      {segment.code} · {segment.name} ({segment.district})
                    </option>
                  ))}
                </select>
              </Field>

              <Field label="What almost happened?" htmlFor="nm-description" hint={`${form.description.length}/600 characters`}>
                <textarea
                  id="nm-description"
                  className="textarea"
                  rows={3}
                  value={form.description}
                  onChange={(e) => update('description', e.target.value)}
                  placeholder="A school bus pulled out without looking; I braked hard and the scooter behind me skidded…"
                  maxLength={600}
                />
              </Field>

              <div className="location-box">
                <div className="location-box-head">
                  <div>
                    <strong>GPS location (optional)</strong>
                    <span className="muted small"> Only captured when you tap the button and allow browser permission.</span>
                  </div>
                  <Button size="sm" variant="secondary" icon="target" loading={geoBusy} onClick={useMyLocation}>
                    Use my location
                  </Button>
                </div>
                {geoNote && <div className="geo-note">{geoNote}</div>}
                <div className="form-grid form-grid-3">
                  <Field label="Latitude" htmlFor="nm-lat">
                    <input id="nm-lat" className="input" inputMode="decimal" value={form.latitude} onChange={(e) => update('latitude', e.target.value)} placeholder="12.9784" />
                  </Field>
                  <Field label="Longitude" htmlFor="nm-lon">
                    <input id="nm-lon" className="input" inputMode="decimal" value={form.longitude} onChange={(e) => update('longitude', e.target.value)} placeholder="80.2209" />
                  </Field>
                  <Field label="Accuracy (m)" htmlFor="nm-acc">
                    <input id="nm-acc" className="input" inputMode="numeric" value={form.accuracy_m} onChange={(e) => update('accuracy_m', e.target.value)} placeholder="10" />
                  </Field>
                </div>
              </div>

              {formError && (
                <div className="form-error" role="alert">
                  <Icon name="alert" size={16} />
                  <span>{formError}</span>
                </div>
              )}

              <div className="form-actions">
                <Button type="submit" variant="primary" icon="plus" loading={busy}>
                  Log near-miss
                </Button>
                <Button variant="ghost" onClick={resetForm} disabled={busy}>
                  Clear text
                </Button>
                {!online && <Badge tone="warn">Offline — will queue</Badge>}
              </div>
            </form>
          </Card>

          <div className="stack">
            {result && (
              <Card title="Near-miss logged & classified" className="result-card">
                <div className="success-burst">
                  <span className="empty-icon success">
                    <Icon name="check" size={18} />
                  </span>
                  <div>
                    <strong>{result.item.public_id}</strong>
                    <p className="muted small">
                      {result.duplicate ? 'Duplicate client event — stored copy returned.' : 'Saved and added to segment evidence.'}
                    </p>
                  </div>
                </div>
                <div className="pattern-box">
                  <span className="eyebrow">Conflict pattern</span>
                  <div className="pattern-name">
                    {result.classifier.pattern_label || PATTERN_LABELS[result.classifier.pattern] || result.classifier.pattern}
                  </div>
                  <div className="row between">
                    <span className="muted small">Classifier confidence</span>
                    <strong>{pct(result.classifier.confidence, 0)}</strong>
                  </div>
                  <Meter value={result.classifier.confidence * 100} tone="info" label="Classifier confidence" />
                </div>

                <h3 className="mini-head">Probability distribution</h3>
                <div className="prob-list">
                  {probabilities.map(([pattern, prob]) => (
                    <div className="prob-row" key={pattern}>
                      <span className="prob-label">{PATTERN_LABELS[pattern] ?? pattern}</span>
                      <Meter value={prob * 100} tone={pattern === result.classifier.pattern ? 'info' : 'neutral'} />
                      <span className="prob-value mono">{pct(prob, 1)}</span>
                    </div>
                  ))}
                </div>

                {result.classifier.key_factors && result.classifier.key_factors.length > 0 && (
                  <>
                    <h3 className="mini-head">Key factors</h3>
                    <ul className="tick-list">
                      {result.classifier.key_factors.map((factor) => (
                        <li key={factor}>{factor}</li>
                      ))}
                    </ul>
                  </>
                )}
                <p className="muted small">{result.classifier.disclaimer}</p>
                <div className="row gap wrap">
                  <Link to="/map" className="btn btn-secondary btn-sm">
                    View risk map
                  </Link>
                  {result.item.segment_id && (
                    <Link to={`/map?segment=${segments?.items.find((s) => s.id === result.item.segment_id)?.code ?? ''}`} className="btn btn-ghost btn-sm">
                      Open linked segment
                    </Link>
                  )}
                </div>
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
                    <p className="muted small">This near-miss will be classified by the server once it syncs. Use the queued chip in the top bar to sync manually.</p>
                  </div>
                </div>
              </Card>
            )}

            <Card title="How the classifier reads a near-miss">
              <p className="muted small">
                A calibrated multinomial logistic regression maps context, involved party, lighting, speed and hour to one of five
                conflict patterns. Trained on clearly-labelled <em>synthetic</em> examples only — it highlights patterns for
                prevention, not blame or fault.
              </p>
              <div className="chips">
                {Object.entries(PATTERN_LABELS).map(([key, label]) => (
                  <span className="chip" key={key}>
                    {label}
                  </span>
                ))}
              </div>
              <p className="muted small">Severity, corroboration and recency feed the segment risk score separately.</p>
            </Card>
          </div>
        </div>
      )}

      <Card
        title="Recent near-misses"
        subtitle="Public list of active journal entries in this demo workspace."
        actions={
          <Button size="sm" variant="ghost" icon="refresh" onClick={() => void load()}>
            Refresh
          </Button>
        }
      >
        {recent && recent.items.length === 0 ? (
          <EmptyState icon="near" title="No near-misses logged yet" hint="Log the first one — every near-miss that is recorded is one less surprise for the next rider." />
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Report</th>
                  <th>Pattern</th>
                  <th>Context / party</th>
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
                    <td>
                      {item.pattern ? (
                        <>
                          <Badge tone="info">{PATTERN_LABELS[item.pattern] ?? item.pattern}</Badge>
                          {item.pattern_confidence !== null && item.pattern_confidence !== undefined && (
                            <div className="muted small">{pct(item.pattern_confidence, 0)} confidence</div>
                          )}
                        </>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="small">
                      {NEAR_MISS_CONTEXT_LABELS[item.context] ?? item.context}
                      <div className="muted">with {INVOLVED_PARTY_LABELS[item.involved_party] ?? item.involved_party}</div>
                    </td>
                    <td>{item.location_text}</td>
                    <td className="small">{item.segment_name ?? '—'}</td>
                    <td>
                      <Badge tone={reportStatusTone(item.status)}>{REPORT_STATUS_LABELS[item.status] ?? item.status}</Badge>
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
