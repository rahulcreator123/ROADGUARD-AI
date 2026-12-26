import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../context/ToastContext'
import { api, errorMessage, type IncidentListOut, type IncidentOut } from '../lib/client'
import {
  ASSIGNMENT_STATUS_LABELS,
  EVENT_TYPE_LABELS,
  fmtCoord,
  fmtDateTime,
  INCIDENT_STATUS_LABELS,
  incidentStatusTone,
  pct,
  PRIORITY_LABELS,
  timeAgo,
  TRIGGER_LABELS,
  TRAVEL_MODE_LABELS,
  TRAVEL_MODES,
} from '../lib/format'
import { Icon } from '../components/Icons'
import { Badge, Button, Card, EmptyState, ErrorBlock, Field, LoadingBlock, PageHeader } from '../components/ui'

const NEXT_ASSIGNMENT_STATUS: Record<string, string[]> = {
  notified: ['accepted', 'unavailable'],
  accepted: ['en_route', 'unavailable'],
  en_route: ['on_scene', 'unavailable'],
  on_scene: ['completed', 'unavailable'],
}

const ACTIVE_STATUSES = new Set(['awaiting_confirmation', 'confirmed', 'escalated_simulated'])

function priorityTone(priority: string): 'danger' | 'high' | 'warn' | 'neutral' {
  if (priority === 'P1') return 'danger'
  if (priority === 'P2') return 'high'
  if (priority === 'P3') return 'warn'
  return 'neutral'
}

function assignmentTone(status: string): 'success' | 'info' | 'warn' | 'danger' | 'neutral' {
  if (status === 'completed' || status === 'on_scene') return 'success'
  if (status === 'en_route' || status === 'accepted') return 'info'
  if (status === 'notified') return 'warn'
  if (status === 'unavailable') return 'danger'
  return 'neutral'
}

export function EmergencyPage() {
  const { user } = useAuth()
  const { notify } = useToast()
  const [searchParams, setSearchParams] = useSearchParams()
  const isAdmin = user?.role === 'admin'
  const scopeParam = isAdmin ? 'false' : 'true'

  const [incidents, setIncidents] = useState<IncidentOut[]>([])
  const [selected, setSelected] = useState<IncidentOut | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [filter, setFilter] = useState<'all' | 'active' | 'closed'>('all')
  const [actionBusy, setActionBusy] = useState<string | null>(null)
  const [actionError, setActionError] = useState<string | null>(null)
  const [note, setNote] = useState('')

  const [description, setDescription] = useState('')
  const [locationText, setLocationText] = useState('')
  const [priority, setPriority] = useState('auto')
  const [mode, setMode] = useState('')
  const [geoBusy, setGeoBusy] = useState(false)
  const [geo, setGeo] = useState<{ lat: number; lon: number; acc: number } | null>(null)
  const [geoNote, setGeoNote] = useState<string | null>(null)
  const [createBusy, setCreateBusy] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)

  const selectedIdRef = useRef<string | null>(null)
  selectedIdRef.current = selected?.public_id ?? null

  const applyUpdated = useCallback((updated: IncidentOut) => {
    setIncidents((current) => {
      const exists = current.some((entry) => entry.public_id === updated.public_id)
      return exists ? current.map((entry) => (entry.public_id === updated.public_id ? updated : entry)) : [updated, ...current]
    })
    setSelected(updated)
    selectedIdRef.current = updated.public_id
  }, [])

  const selectIncident = (incident: IncidentOut) => {
    setSelected(incident)
    selectedIdRef.current = incident.public_id
    setActionError(null)
    setNote('')
    setSearchParams({ focus: incident.public_id }, { replace: true })
  }

  useEffect(() => {
    let active = true
    const init = async () => {
      setError(null)
      try {
        const wantedParam = searchParams.get('focus')
        const data = await api.get<IncidentListOut>(`/api/incidents?mine=${scopeParam}&limit=100`)
        if (!active) return
        setIncidents(data.items)
        let wanted = wantedParam ?? data.items[0]?.public_id ?? null
        if (wanted && data.items.some((entry) => entry.public_id === wanted)) {
          const found = data.items.find((entry) => entry.public_id === wanted) ?? null
          setSelected(found)
          selectedIdRef.current = found?.public_id ?? null
        } else if (wanted) {
          try {
            const detail = await api.get<IncidentOut>(`/api/incidents/${wanted}`)
            if (!active) return
            setSelected(detail)
            selectedIdRef.current = detail.public_id
            setIncidents((current) => (current.some((entry) => entry.public_id === detail.public_id) ? current : [detail, ...current]))
          } catch {
            if (!active) return
            notify(`Incident ${wanted} was not found or is not accessible with this account.`, 'warn')
            wanted = data.items[0]?.public_id ?? null
            const fallback = wanted ? data.items.find((entry) => entry.public_id === wanted) ?? null : null
            setSelected(fallback)
            selectedIdRef.current = fallback?.public_id ?? null
          }
        }
        const finalId = selectedIdRef.current
        if (finalId && finalId !== wantedParam) setSearchParams({ focus: finalId }, { replace: true })
      } catch (err) {
        if (active) setError(errorMessage(err))
      } finally {
        if (active) setLoading(false)
      }
    }
    void init()
    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    const timer = window.setInterval(async () => {
      if (document.visibilityState !== 'visible') return
      try {
        const data = await api.get<IncidentListOut>(`/api/incidents?mine=${scopeParam}&limit=100`)
        setIncidents(data.items)
        const wanted = selectedIdRef.current
        if (wanted) {
          const match = data.items.find((entry) => entry.public_id === wanted)
          if (match) setSelected((current) => (current && current.public_id === wanted ? match : current))
        }
      } catch {}
    }, 10000)
    return () => window.clearInterval(timer)
  }, [scopeParam])

  const useMyLocation = () => {
    if (!('geolocation' in navigator)) {
      setGeoNote('Geolocation is not available in this browser. You can create the incident with a typed location instead.')
      return
    }
    setGeoBusy(true)
    setGeoNote(null)
    navigator.geolocation.getCurrentPosition(
      (position) => {
        setGeo({
          lat: Number(position.coords.latitude.toFixed(6)),
          lon: Number(position.coords.longitude.toFixed(6)),
          acc: Math.round(position.coords.accuracy),
        })
        setGeoNote(`Location captured (±${Math.round(position.coords.accuracy)} m). It will be shared with this incident.`)
        setGeoBusy(false)
      },
      (geoError) => {
        setGeoBusy(false)
        const messages: Record<number, string> = {
          1: 'Location permission denied. You can still create the incident with your typed landmark.',
          2: 'Location unavailable right now.',
          3: 'Location request timed out.',
        }
        setGeoNote(messages[geoError.code] ?? 'Could not get your location.')
      },
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 },
    )
  }

  const createIncident = async (event: FormEvent) => {
    event.preventDefault()
    setCreateError(null)
    if (description.trim().length < 3) {
      setCreateError('Describe what is happening (at least 3 characters).')
      return
    }
    setCreateBusy(true)
    try {
      const payload: Record<string, unknown> = {
        description: description.trim(),
        location_text: locationText.trim() || 'Location shared by user',
      }
      if (priority !== 'auto') payload.priority = priority
      if (mode) payload.mode = mode
      if (geo) {
        payload.latitude = geo.lat
        payload.longitude = geo.lon
        payload.accuracy_m = geo.acc
      }
      const created = await api.post<IncidentOut>('/api/incidents', payload)
      applyUpdated(created)
      setSearchParams({ focus: created.public_id }, { replace: true })
      setDescription('')
      setLocationText('')
      setPriority('auto')
      setMode('')
      setGeo(null)
      setGeoNote(null)
      setNote('')
      notify(`Incident ${created.public_id} created (${created.priority}) — awaiting your confirmation.`, 'success')
    } catch (err) {
      setCreateError(errorMessage(err))
    } finally {
      setCreateBusy(false)
    }
  }

  const runAction = async (path: string, body: Record<string, unknown>, busyKey: string, successMessage: string) => {
    setActionBusy(busyKey)
    setActionError(null)
    try {
      const updated = await api.post<IncidentOut>(path, body)
      applyUpdated(updated)
      setNote('')
      notify(successMessage, 'success')
    } catch (err) {
      setActionError(errorMessage(err))
      notify(errorMessage(err), 'error')
    } finally {
      setActionBusy(null)
    }
  }

  const visibleIncidents = incidents.filter((incident) => {
    if (filter === 'active') return ACTIVE_STATUSES.has(incident.status)
    if (filter === 'closed') return !ACTIVE_STATUSES.has(incident.status)
    return true
  })

  if (loading) return <LoadingBlock label="Opening the incident desk…" />
  if (error && incidents.length === 0) return <ErrorBlock message={error} onRetry={() => window.location.reload()} />

  return (
    <div className="page">
      <PageHeader
        eyebrow="Rescue · simulated dispatch"
        title="Emergency & incident desk"
        subtitle="Confirm or cancel sensor-triggered incidents, start a simulated dispatch, track responder units and close the loop with a timeline."
        actions={
          <a href="tel:112" className="btn btn-danger btn-lg">
            <Icon name="phone" size={18} />
            <span>Call 112 now</span>
          </a>
        }
      />

      <div className="emergency-banner" role="alert">
        <span className="emergency-banner-icon">
          <Icon name="alert" size={22} />
        </span>
        <div>
          <strong>This is a simulation. No real ambulance, police or emergency contact is contacted.</strong>
          <p>
            If you or someone else is in danger, stop using this app and call <a href="tel:112">112</a> (India's national emergency number) or your local emergency number immediately.
          </p>
        </div>
        <a href="tel:112" className="btn btn-danger btn-md emergency-banner-call">
          <Icon name="phone" size={16} />
          <span>112</span>
        </a>
      </div>

      <div className="emergency-layout">
        <div className="stack">
          <Card
            title="Incidents"
            subtitle={isAdmin ? 'Admin view: all users in the workspace.' : 'Incidents linked to your account.'}
            actions={<span className="muted small">{incidents.length} total</span>}
          >
            <div className="row gap wrap filter-row">
              {(['all', 'active', 'closed'] as const).map((option) => (
                <button
                  key={option}
                  type="button"
                  className={`pill ${filter === option ? 'active' : ''}`}
                  onClick={() => setFilter(option)}
                >
                  {option === 'all' ? 'All' : option === 'active' ? 'Active' : 'Closed'}
                  <span className="pill-count">
                    {option === 'all'
                      ? incidents.length
                      : option === 'active'
                        ? incidents.filter((incident) => ACTIVE_STATUSES.has(incident.status)).length
                        : incidents.filter((incident) => !ACTIVE_STATUSES.has(incident.status)).length}
                  </span>
                </button>
              ))}
            </div>

            {visibleIncidents.length === 0 ? (
              <EmptyState icon="shield" title="No incidents in this view" hint="Use the form below to create a manual incident, or run the s4-crash-workflow demo scenario." />
            ) : (
              <div className="incident-list">
                {visibleIncidents.map((incident) => (
                  <button
                    key={incident.public_id}
                    type="button"
                    className={`incident-card ${selected?.public_id === incident.public_id ? 'selected' : ''}`}
                    onClick={() => selectIncident(incident)}
                  >
                    <div className="incident-card-top">
                      <span className="mono incident-id">{incident.public_id}</span>
                      <span className="muted small">{timeAgo(incident.created_at)}</span>
                    </div>
                    <div className="row gap wrap incident-card-badges">
                      <Badge tone={priorityTone(incident.priority)}>{PRIORITY_LABELS[incident.priority] ?? incident.priority}</Badge>
                      <Badge tone={incidentStatusTone(incident.status)} dot>
                        {INCIDENT_STATUS_LABELS[incident.status] ?? incident.status}
                      </Badge>
                      {incident.confirmation_overdue && incident.status === 'awaiting_confirmation' && <Badge tone="danger">overdue</Badge>}
                    </div>
                    <p className="incident-card-desc">{incident.description}</p>
                    <div className="incident-card-foot">
                      <span className="muted small">
                        <Icon name="pin" size={12} /> {incident.location_text}
                      </span>
                      <span className="muted small">{TRIGGER_LABELS[incident.trigger] ?? incident.trigger}</span>
                    </div>
                  </button>
                ))}
              </div>
            )}
          </Card>

          <Card title="Create an incident manually" subtitle="For when you need help but no sensor window triggered. You will still confirm before dispatch.">
            <form className="stack" onSubmit={createIncident} noValidate>
              <Field label="What is happening?" htmlFor="inc-description" required hint={`${description.length}/600 characters`}>
                <textarea
                  id="inc-description"
                  className="textarea"
                  rows={3}
                  value={description}
                  onChange={(e) => setDescription(e.target.value)}
                  placeholder="e.g. Two-wheeler skidded near the Velachery bus stop; rider is conscious but needs help."
                  maxLength={600}
                />
              </Field>
              <Field label="Landmark / location description" htmlFor="inc-location" hint="Leave blank to use the default 'Location shared by user'.">
                <input
                  id="inc-location"
                  className="input"
                  type="text"
                  value={locationText}
                  onChange={(e) => setLocationText(e.target.value)}
                  placeholder="e.g. Velachery main road, opposite bus stop"
                  maxLength={160}
                />
              </Field>
              <div className="form-grid">
                <Field label="Priority" htmlFor="inc-priority" hint="Auto is based on incident evidence.">
                  <select id="inc-priority" className="select" value={priority} onChange={(e) => setPriority(e.target.value)}>
                    <option value="auto">Auto (P3 default for manual)</option>
                    <option value="P1">P1 · Critical</option>
                    <option value="P2">P2 · Serious</option>
                    <option value="P3">P3 · Moderate</option>
                    <option value="P4">P4 · Low</option>
                  </select>
                </Field>
                <Field label="Your travel mode (optional)" htmlFor="inc-mode">
                  <select id="inc-mode" className="select" value={mode} onChange={(e) => setMode(e.target.value)}>
                    <option value="">Not specified</option>
                    {TRAVEL_MODES.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </Field>
              </div>
              <div className="location-box">
                <div className="location-box-head">
                  <div>
                    <strong>Share your location (optional)</strong>
                    <span className="muted small"> Captured only when you tap the button and allow browser permission.</span>
                  </div>
                  <Button size="sm" variant="secondary" icon="target" loading={geoBusy} onClick={useMyLocation}>
                    Use my location
                  </Button>
                </div>
                {geoNote && <div className="geo-note">{geoNote}</div>}
                {geo && (
                  <div className="chips">
                    <span className="chip mono">{fmtCoord(geo.lat, geo.lon)}</span>
                    <span className="chip">±{geo.acc} m</span>
                    <button type="button" className="chip chip-btn" onClick={() => { setGeo(null); setGeoNote(null) }}>
                      Remove location
                    </button>
                  </div>
                )}
              </div>
              {createError && (
                <div className="form-error" role="alert">
                  <Icon name="alert" size={16} />
                  <span>{createError}</span>
                </div>
              )}
              <Button type="submit" variant="danger" icon="plus" loading={createBusy}>
                Create incident
              </Button>
            </form>
          </Card>
        </div>

        <div className="stack">
          {!selected ? (
            <Card title="Incident workflow">
              <EmptyState icon="phone" title="Select an incident" hint="Pick an incident from the list, create one manually, or run the crash workflow demo to see the full rescue path." />
            </Card>
          ) : (
            <>
              <Card
                title={`${selected.public_id} · ${PRIORITY_LABELS[selected.priority] ?? selected.priority}`}
                subtitle={`${TRIGGER_LABELS[selected.trigger] ?? selected.trigger} · created ${fmtDateTime(selected.created_at)}${selected.mode ? ` · ${TRAVEL_MODE_LABELS[selected.mode] ?? selected.mode}` : ''}`}
                actions={
                  <Badge tone={incidentStatusTone(selected.status)} dot>
                    {INCIDENT_STATUS_LABELS[selected.status] ?? selected.status}
                  </Badge>
                }
              >
                <div className="stack">
                  <p className="incident-detail-desc">{selected.description}</p>

                  <div className="chips">
                    <span className="chip">
                      <Icon name="pin" size={12} /> {selected.location_text}
                    </span>
                    {selected.latitude !== null && selected.latitude !== undefined ? (
                      <span className="chip mono">
                        {fmtCoord(selected.latitude, selected.longitude)} · {selected.location_source.replace(/_/g, ' ')}
                      </span>
                    ) : (
                      <span className="chip">No GPS coordinates</span>
                    )}
                    {selected.suspicion_score !== null && selected.suspicion_score !== undefined && (
                      <span className="chip">Suspicion {pct(selected.suspicion_score, 0)}</span>
                    )}
                    {selected.confidence !== null && selected.confidence !== undefined && <span className="chip">Confidence {pct(selected.confidence, 0)}</span>}
                    {selected.is_simulation && <span className="chip">Simulation flag</span>}
                    {selected.sensor_event_public_id && <span className="chip mono">Evidence {selected.sensor_event_public_id}</span>}
                  </div>

                  <div className="callout callout-neutral compact">
                    <Icon name="shield" size={16} />
                    <div>
                      <strong>Human-in-the-loop by design.</strong> Sensor fusion can only create an incident in <em>awaiting confirmation</em>. Nothing is escalated to simulated dispatch until you confirm or a very-high-suspicion timeout is handled.
                    </div>
                  </div>

                  {selected.status === 'awaiting_confirmation' && selected.confirmation_deadline && (
                    <div className={`callout compact ${selected.confirmation_overdue ? 'callout-danger' : 'callout-warn'}`}>
                      <Icon name="clock" size={16} />
                      <div>
                        {selected.confirmation_overdue
                          ? `The confirmation window expired at ${fmtDateTime(selected.confirmation_deadline)}.${(selected.suspicion_score ?? 0) >= 0.85 ? ' Very high suspicion: timeout escalation is available below.' : ' Suspicion is below the very-high threshold, so only you can confirm.'}`
                          : `Please confirm or cancel. Confirmation deadline: ${fmtDateTime(selected.confirmation_deadline)}.`}
                      </div>
                    </div>
                  )}

                  {selected.status !== 'resolved' && selected.status !== 'cancelled_false_alarm' && (
                    <div className="action-panel">
                      <label className="field">
                        <span>Optional note for the timeline</span>
                        <input
                          className="input"
                          type="text"
                          value={note}
                          onChange={(e) => setNote(e.target.value)}
                          placeholder="e.g. Rider is conscious, bystanders assisting"
                          maxLength={300}
                        />
                      </label>
                      {actionError && (
                        <div className="form-error" role="alert">
                          <Icon name="alert" size={16} />
                          <span>{actionError}</span>
                        </div>
                      )}
                      <div className="row gap wrap">
                        {selected.status === 'awaiting_confirmation' && (
                          <>
                            <Button
                              variant="danger"
                              icon="check"
                              loading={actionBusy === 'confirm'}
                              disabled={actionBusy !== null}
                              onClick={() => void runAction(`/api/incidents/${selected.public_id}/confirm`, { note: note.trim() || null }, 'confirm', 'Incident confirmed. Simulated dispatch is the next step — no real services have been contacted.')}
                            >
                              Confirm — I need help
                            </Button>
                            <Button
                              variant="secondary"
                              icon="close"
                              loading={actionBusy === 'cancel'}
                              disabled={actionBusy !== null}
                              onClick={() => void runAction(`/api/incidents/${selected.public_id}/cancel`, { note: note.trim() || null }, 'cancel', 'Incident cancelled as a false alarm. No dispatch was started.')}
                            >
                              I'm safe — false alarm
                            </Button>
                            {selected.confirmation_overdue && (selected.suspicion_score ?? 0) >= 0.85 && (
                              <Button
                                variant="warn"
                                icon="alert"
                                loading={actionBusy === 'escalate_timeout'}
                                disabled={actionBusy !== null}
                                onClick={() =>
                                  void runAction(
                                    `/api/incidents/${selected.public_id}/escalate`,
                                    { reason: 'confirmation_timeout', note: note.trim() || null },
                                    'escalate_timeout',
                                    'Timeout escalation recorded. Simulated dispatch started — no real services were contacted.',
                                  )
                                }
                              >
                                Escalate on timeout (simulated)
                              </Button>
                            )}
                          </>
                        )}

                        {selected.status === 'confirmed' && (
                          <>
                            <Button
                              variant="danger"
                              icon="phone"
                              loading={actionBusy === 'escalate'}
                              disabled={actionBusy !== null}
                              onClick={() =>
                                void runAction(
                                  `/api/incidents/${selected.public_id}/escalate`,
                                  { reason: 'operator', note: note.trim() || null },
                                  'escalate',
                                  'Simulated dispatch started. Responders and emergency contacts are simulated.',
                                )
                              }
                            >
                              Start simulated dispatch
                            </Button>
                            <Button
                              variant="secondary"
                              icon="check"
                              loading={actionBusy === 'resolve'}
                              disabled={actionBusy !== null}
                              onClick={() => void runAction(`/api/incidents/${selected.public_id}/resolve`, { note: note.trim() || null }, 'resolve', 'Incident resolved without dispatch.')}
                            >
                              Resolve without dispatch
                            </Button>
                            <Button
                              variant="ghost"
                              icon="close"
                              loading={actionBusy === 'cancel'}
                              disabled={actionBusy !== null}
                              onClick={() => void runAction(`/api/incidents/${selected.public_id}/cancel`, { note: note.trim() || null }, 'cancel', 'Incident cancelled as a false alarm.')}
                            >
                              Cancel — false alarm
                            </Button>
                          </>
                        )}

                        {selected.status === 'escalated_simulated' && (
                          <Button
                            variant="primary"
                            icon="check"
                            loading={actionBusy === 'resolve'}
                            disabled={actionBusy !== null}
                            onClick={() => void runAction(`/api/incidents/${selected.public_id}/resolve`, { note: note.trim() || null }, 'resolve', 'Incident resolved. The simulated dispatch is closed.')}
                          >
                            Mark resolved
                          </Button>
                        )}
                      </div>
                    </div>
                  )}

                  {selected.status === 'resolved' && (
                    <div className="callout callout-success compact">
                      <Icon name="check" size={16} />
                      <div>
                        Resolved {selected.resolved_at ? fmtDateTime(selected.resolved_at) : ''}. {selected.escalated_at ? `Simulated dispatch began ${fmtDateTime(selected.escalated_at)}.` : 'No dispatch was started.'}
                      </div>
                    </div>
                  )}
                  {selected.status === 'cancelled_false_alarm' && (
                    <div className="callout callout-neutral compact">
                      <Icon name="info" size={16} />
                      <div>Cancelled as a false alarm{selected.cancelled_at ? ` at ${fmtDateTime(selected.cancelled_at)}` : ''}. No responder or contact was notified.</div>
                    </div>
                  )}
                </div>
              </Card>

              {selected.status === 'escalated_simulated' && (
                <Card
                  title="Responder units (simulated)"
                  subtitle="No real ambulance, police unit or volunteer is contacted. Advance statuses to walk through the simulated rescue."
                >
                  {selected.assignments.length === 0 ? (
                    <EmptyState icon="phone" title="No units assigned" hint="Simulated dispatch did not return any units for this incident." />
                  ) : (
                    <div className="assignment-list">
                      {selected.assignments.map((assignment) => (
                        <div className="assignment-card" key={assignment.id}>
                          <div className="assignment-head">
                            <div>
                              <div className="assignment-name">
                                {assignment.responder_name} <span className="muted small">· {assignment.responder_kind.replace(/_/g, ' ')}</span>
                              </div>
                              <div className="muted small">
                                {assignment.responder_phone} · ETA {assignment.eta_minutes !== null && assignment.eta_minutes !== undefined ? `${assignment.eta_minutes.toFixed(1)} min` : '—'} · {assignment.distance_km !== null && assignment.distance_km !== undefined ? `${assignment.distance_km.toFixed(1)} km` : '—'}
                              </div>
                            </div>
                            <div className="row gap wrap">
                              <Badge tone={assignmentTone(assignment.status)} dot>
                                {ASSIGNMENT_STATUS_LABELS[assignment.status] ?? assignment.status}
                              </Badge>
                              {assignment.is_simulated && <Badge tone="sim">simulated</Badge>}
                            </div>
                          </div>
                          {assignment.note && <p className="muted small">{assignment.note}</p>}
                          {NEXT_ASSIGNMENT_STATUS[assignment.status] && (
                            <div className="row gap wrap">
                              {NEXT_ASSIGNMENT_STATUS[assignment.status].map((next) => (
                                <Button
                                  key={next}
                                  size="sm"
                                  variant={next === 'unavailable' ? 'ghost' : 'secondary'}
                                  loading={actionBusy === `assign-${assignment.id}-${next}`}
                                  disabled={actionBusy !== null}
                                  onClick={() =>
                                    void runAction(
                                      `/api/incidents/${selected.public_id}/assignments/${assignment.id}/advance`,
                                      { status: next, note: null },
                                      `assign-${assignment.id}-${next}`,
                                      `${assignment.responder_name} marked ${ASSIGNMENT_STATUS_LABELS[next] ?? next} (simulated).`,
                                    )
                                  }
                                >
                                  Mark {ASSIGNMENT_STATUS_LABELS[next] ?? next}
                                </Button>
                              ))}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </Card>
              )}

              <Card title="Incident timeline" subtitle="Every state change, notification and evidence link, newest last.">
                <ol className="timeline">
                  {selected.events.map((event) => (
                    <li className="timeline-item" key={event.id}>
                      <span className="timeline-dot" aria-hidden="true" />
                      <div className="timeline-body">
                        <div className="timeline-head">
                          <strong>{EVENT_TYPE_LABELS[event.event_type] ?? event.event_type.replace(/_/g, ' ')}</strong>
                          <span className="muted small">{fmtDateTime(event.at)}</span>
                        </div>
                        <div className="muted small">by {event.actor}</div>
                        {event.note && <p className="timeline-note">{event.note}</p>}
                      </div>
                    </li>
                  ))}
                </ol>
              </Card>
            </>
          )}

          <Card title="How the rescue workflow works">
            <ol className="step-list">
              <li>
                <strong>Evidence arrives.</strong> A sensor window, or your manual report, raises an incident in <em>awaiting confirmation</em> with a 60-second default deadline.
              </li>
              <li>
                <strong>You decide.</strong> Confirm if you need help, or mark it safe / false alarm. A single unusual motion never auto-dispatches.
              </li>
              <li>
                <strong>Simulated dispatch.</strong> After confirmation, the nearest simulated ambulance, police and volunteer units plus your emergency contacts are "notified" — only inside this demo database.
              </li>
              <li>
                <strong>Track & close.</strong> Advance each unit's status until resolved. Every step is written to the timeline and audit log.
              </li>
            </ol>
          </Card>
        </div>
      </div>
    </div>
  )
}
