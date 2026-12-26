import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useOffline } from '../context/OfflineContext'
import { useToast } from '../context/ToastContext'
import {
  ApiError,
  api,
  errorMessage,
  type IncidentOut,
  type SampleOut,
  type SensorAlertOut,
  type SensorEventListOut,
  type SensorEventOut,
  type SensorIngestOut,
  type SessionListOut,
  type SessionOut,
  type WindowTemplateOut,
} from '../lib/client'
import { loadQueue } from '../lib/offlineQueue'
import {
  CLASSIFICATION_LABELS,
  fmtDateTime,
  LEVEL_LABELS,
  newClientEventId,
  pct,
  timeAgo,
  TRAVEL_MODE_LABELS,
  TRAVEL_MODES,
  WINDOW_KINDS,
} from '../lib/format'
import { Icon } from '../components/Icons'
import { Badge, Button, Card, EmptyState, ErrorBlock, LoadingBlock, Meter, PageHeader } from '../components/ui'

interface LiveCapture {
  stop: () => void
}

interface GeoFix {
  lat: number
  lon: number
  acc: number | null
}

function suspicionTone(level: string): 'low' | 'moderate' | 'high' | 'critical' | 'neutral' {
  if (level === 'very_high') return 'critical'
  if (level === 'high') return 'high'
  if (level === 'moderate') return 'moderate'
  if (level === 'low') return 'low'
  return 'neutral'
}

function levelLabel(level: string): string {
  if (level === 'very_high') return 'Very high'
  return LEVEL_LABELS[level] ?? level
}

function windowLabel(kind: string): string {
  return WINDOW_KINDS.find((entry) => entry.value === kind)?.label ?? kind
}

function windowHint(kind: string): string {
  return WINDOW_KINDS.find((entry) => entry.value === kind)?.hint ?? ''
}

export function LiveMonitorPage() {
  const { settings } = useAuth()
  const { online, enqueue, refreshQueue, queue } = useOffline()
  const { notify } = useToast()

  const [mode, setMode] = useState('two_wheeler')
  const [source, setSource] = useState<'live' | 'simulation'>('simulation')
  const [session, setSession] = useState<SessionOut | null>(null)
  const [recentSessions, setRecentSessions] = useState<SessionOut[]>([])
  const [events, setEvents] = useState<SensorEventOut[]>([])
  const [eventsTotal, setEventsTotal] = useState(0)
  const [selected, setSelected] = useState<SensorEventOut | null>(null)
  const [anomaliesOnly, setAnomaliesOnly] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [sessionBusy, setSessionBusy] = useState(false)
  const [sessionError, setSessionError] = useState<string | null>(null)
  const [capturing, setCapturing] = useState(false)
  const [kind, setKind] = useState('crash_impact')
  const [seed, setSeed] = useState(42)
  const [template, setTemplate] = useState<WindowTemplateOut | null>(null)
  const [templateLoading, setTemplateLoading] = useState(false)
  const [injecting, setInjecting] = useState(false)
  const [injectError, setInjectError] = useState<string | null>(null)
  const [alert, setAlert] = useState<SensorAlertOut | null>(null)
  const [incident, setIncident] = useState<IncidentOut | null>(null)
  const [lastEvent, setLastEvent] = useState<SensorEventOut | null>(null)
  const [feedbackBusy, setFeedbackBusy] = useState(false)

  const captureRef = useRef<LiveCapture | null>(null)
  const geoRef = useRef<GeoFix | null>(null)
  const bufferRef = useRef<SampleOut[]>([])
  const liveStartRef = useRef(0)
  const sendingRef = useRef(false)
  const offlineWarnedRef = useRef(false)
  const selectedRef = useRef<SensorEventOut | null>(null)
  const settingsRef = useRef(settings)
  const firstFilterRender = useRef(true)

  selectedRef.current = selected
  settingsRef.current = settings

  const stopCapture = useCallback(() => {
    captureRef.current?.stop()
    captureRef.current = null
    geoRef.current = null
    setCapturing(false)
  }, [])

  const handleIngest = useCallback(
    (data: SensorIngestOut) => {
      setLastEvent(data.event)
      setAlert(data.alert)
      setIncident(data.incident)
      setSelected(data.event)
      setEvents((current) => [data.event, ...current.filter((entry) => entry.public_id !== data.event.public_id)].slice(0, 60))
      setEventsTotal((total) => total + 1)
      setSession((current) =>
        current && current.session_id === data.event.session_id
          ? {
              ...current,
              window_count: current.window_count + (data.duplicate ? 0 : 1),
              anomaly_count: current.anomaly_count + (!data.duplicate && data.event.is_anomaly ? 1 : 0),
              event_count: current.event_count + (data.duplicate ? 0 : 1),
              last_lat: data.event.latitude ?? current.last_lat,
              last_lon: data.event.longitude ?? current.last_lon,
            }
          : current,
      )
      if (data.alert) {
        notify(data.alert.title, data.alert.level === 'danger' ? 'error' : data.alert.level === 'warning' ? 'warn' : 'info')
      }
    },
    [notify],
  )

  const loadSessions = useCallback(async () => {
    const data = await api.get<SessionListOut>('/api/sensors/sessions?mine=true&limit=10')
    setRecentSessions(data.items)
    const active = data.items.find((entry) => entry.status === 'active') ?? null
    setSession(active)
    return active
  }, [])

  const fetchEvents = useCallback(
    async (onlyAnomalies: boolean) => {
      const data = await api.get<SensorEventListOut>(`/api/sensors/events?mine=true&limit=40${onlyAnomalies ? '&anomalies_only=true' : ''}`)
      setEvents(data.items)
      setEventsTotal(data.total)
      const current = selectedRef.current
      if (current) {
        const match = data.items.find((entry) => entry.public_id === current.public_id)
        if (match) setSelected(match)
        else if (onlyAnomalies) setSelected(null)
      } else {
        setSelected(data.items[0] ?? null)
      }
    },
    [],
  )

  const loadAll = useCallback(async () => {
    setError(null)
    try {
      const [, evs] = await Promise.all([
        loadSessions(),
        api.get<SensorEventListOut>('/api/sensors/events?mine=true&limit=40'),
      ])
      setEvents(evs.items)
      setEventsTotal(evs.total)
      setSelected((current) => current ?? evs.items[0] ?? null)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [loadSessions])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  useEffect(() => {
    if (firstFilterRender.current) {
      firstFilterRender.current = false
      return
    }
    setSelected(null)
    void fetchEvents(anomaliesOnly).catch(() => undefined)
  }, [anomaliesOnly, fetchEvents])

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState !== 'visible') return
      void fetchEvents(anomaliesOnly).catch(() => undefined)
      void loadSessions()
        .then((active) => {
          if (!active) setSession((current) => (current && current.status === 'active' ? null : current))
        })
        .catch(() => undefined)
    }, 15000)
    return () => window.clearInterval(timer)
  }, [anomaliesOnly, fetchEvents, loadSessions])

  useEffect(
    () => () => {
      captureRef.current?.stop()
      captureRef.current = null
    },
    [],
  )

  useEffect(() => {
    if (!Number.isInteger(seed) || seed < 0 || seed > 100000) {
      setTemplate(null)
      return
    }
    const controller = new AbortController()
    setTemplateLoading(true)
    api
      .get<WindowTemplateOut>(`/api/demo/window-template/${kind}?seed=${seed}`, controller.signal)
      .then((data) => {
        setTemplate(data)
        setTemplateLoading(false)
      })
      .catch((err) => {
        if (err instanceof DOMException && err.name === 'AbortError') return
        setTemplate(null)
        setTemplateLoading(false)
      })
    return () => controller.abort()
  }, [kind, seed])

  const sendLiveWindow = useCallback(
    async (payload: Record<string, unknown>) => {
      sendingRef.current = true
      try {
        const data = await api.post<SensorIngestOut>('/api/sensors/events', payload)
        offlineWarnedRef.current = false
        handleIngest(data)
      } catch (err) {
        if (err instanceof ApiError && err.status === 0) {
          if (!loadQueue().some((item) => item.kind === 'sensor_window') && loadQueue().length < 20) {
            enqueue({ kind: 'sensor_window', label: 'Live sensor window', path: '/api/sensors/events', payload })
          }
          if (!offlineWarnedRef.current) {
            offlineWarnedRef.current = true
            notify('Connection lost while capturing. One live window is queued; further windows are paused until you reconnect.', 'warn')
          }
        } else if (err instanceof ApiError && err.status === 409) {
          notify('This session has ended on the server. Start a new session to continue.', 'warn')
          setSession(null)
          stopCapture()
        } else {
          notify(errorMessage(err), 'error')
        }
      } finally {
        sendingRef.current = false
        refreshQueue()
      }
    },
    [enqueue, handleIngest, notify, refreshQueue, stopCapture],
  )

  const beginLiveCapture = useCallback(
    async (sessionId: string) => {
      if (captureRef.current) return
      const MotionCtor = window.DeviceMotionEvent as
        | (typeof DeviceMotionEvent & { requestPermission?: () => Promise<'granted' | 'denied'> })
        | undefined
      if (!MotionCtor) {
        notify('Motion sensors are not available in this browser. Simulated windows still work.', 'warn')
        return
      }
      try {
        if (typeof MotionCtor.requestPermission === 'function') {
          const permission = await MotionCtor.requestPermission()
          if (permission !== 'granted') {
            notify('Motion permission was not granted. Allow motion access or use simulated windows.', 'warn')
            return
          }
        }
      } catch {
        notify('Could not request motion permission. Use simulated windows on this device.', 'warn')
        return
      }

      bufferRef.current = []
      liveStartRef.current = performance.now()
      geoRef.current = null

      const onMotion = (event: DeviceMotionEvent) => {
        const acc = event.accelerationIncludingGravity ?? event.acceleration
        if (!acc || acc.x === null || acc.x === undefined || acc.y === null || acc.y === undefined || acc.z === null || acc.z === undefined) return
        const now = performance.now()
        let t = Math.round(now - liveStartRef.current)
        if (t > 14999) {
          liveStartRef.current = now
          bufferRef.current = []
          t = 0
        }
        const rot = event.rotationRate
        bufferRef.current.push({
          t_ms: t,
          ax: Number(acc.x.toFixed(3)),
          ay: Number(acc.y.toFixed(3)),
          az: Number(acc.z.toFixed(3)),
          gx: Number((rot?.beta ?? 0).toFixed(1)),
          gy: Number((rot?.gamma ?? 0).toFixed(1)),
          gz: Number((rot?.alpha ?? 0).toFixed(1)),
        })
        if (bufferRef.current.length < 100) return
        if (sendingRef.current) {
          bufferRef.current = bufferRef.current.slice(-50)
          return
        }
        const windowSamples = bufferRef.current.slice(-100).map((sample, _index, all) => ({
          ...sample,
          t_ms: Math.max(0, sample.t_ms - all[0].t_ms),
        }))
        bufferRef.current = []
        const payload: Record<string, unknown> = {
          session_id: sessionId,
          client_event_id: newClientEventId('live'),
          samples: windowSamples,
          source: 'live',
          note: 'Live browser sensor window',
        }
        const fix = geoRef.current
        if (fix) {
          payload.latitude = fix.lat
          payload.longitude = fix.lon
          if (fix.acc !== null) payload.gps_accuracy_m = fix.acc
        }
        void sendLiveWindow(payload)
      }

      window.addEventListener('devicemotion', onMotion)
      let watchId: number | null = null
      if (settingsRef.current?.location_permission_ack && 'geolocation' in navigator) {
        watchId = navigator.geolocation.watchPosition(
          (position) => {
            geoRef.current = {
              lat: Number(position.coords.latitude.toFixed(6)),
              lon: Number(position.coords.longitude.toFixed(6)),
              acc: Math.round(position.coords.accuracy),
            }
          },
          () => undefined,
          { enableHighAccuracy: true, maximumAge: 15000, timeout: 12000 },
        )
      }
      captureRef.current = {
        stop: () => {
          window.removeEventListener('devicemotion', onMotion)
          if (watchId !== null) navigator.geolocation.clearWatch(watchId)
          bufferRef.current = []
        },
      }
      setCapturing(true)
      notify('Live capture started — a 100-sample window is uploaded about every 5 seconds.', 'info')
    },
    [notify, sendLiveWindow],
  )

  const startSession = async () => {
    setSessionError(null)
    if (source === 'live' && !settings?.sensor_monitoring_consent) {
      setSessionError('Sensor monitoring consent is required for a live session. Enable it in Rider Safety, or use simulation source.')
      return
    }
    setSessionBusy(true)
    try {
      const created = await api.post<SessionOut>('/api/sensors/sessions', { mode, source })
      setSession(created)
      setAlert(null)
      setIncident(null)
      setLastEvent(null)
      notify(`${source === 'live' ? 'Live' : 'Simulation'} session started (${created.session_id}).`, 'success')
      void loadSessions().catch(() => undefined)
      if (source === 'live') await beginLiveCapture(created.session_id)
    } catch (err) {
      setSessionError(errorMessage(err))
    } finally {
      setSessionBusy(false)
    }
  }

  const stopSession = async () => {
    if (!session) return
    setSessionBusy(true)
    setSessionError(null)
    try {
      stopCapture()
      const result = await api.post<{ session: SessionOut; summary: Record<string, unknown> }>(`/api/sensors/sessions/${session.session_id}/stop`)
      notify(`Session stopped — ${result.session.window_count} window${result.session.window_count === 1 ? '' : 's'}, ${result.session.anomaly_count} anomal${result.session.anomaly_count === 1 ? 'y' : 'ies'}.`, 'success')
      setSession(null)
      await loadSessions()
      await fetchEvents(anomaliesOnly)
    } catch (err) {
      setSessionError(errorMessage(err))
    } finally {
      setSessionBusy(false)
    }
  }

  const injectWindow = async () => {
    setInjectError(null)
    setInjecting(true)
    try {
      let sessionId = session?.status === 'active' ? session.session_id : null
      if (!sessionId) {
        const created = await api.post<SessionOut>('/api/sensors/sessions', { mode, source: 'simulation' })
        setSession(created)
        sessionId = created.session_id
        void loadSessions().catch(() => undefined)
      }
      const chosenKind = kind
      const chosenSeed = Number.isInteger(seed) && seed >= 0 && seed <= 100000 ? seed : 42
      const window = await api.get<WindowTemplateOut>(`/api/demo/window-template/${chosenKind}?seed=${chosenSeed}`)
      const payload: Record<string, unknown> = {
        session_id: sessionId,
        client_event_id: newClientEventId('sim'),
        samples: window.samples,
        speed_kmh: window.speed_kmh,
        prev_speed_kmh: window.prev_speed_kmh,
        post_immobility_s: window.post_immobility_s,
        source: 'simulation',
        note: `Simulated ${chosenKind} window (seed ${chosenSeed})`,
      }
      const data = await api.post<SensorIngestOut>('/api/sensors/events', payload)
      handleIngest(data)
      await fetchEvents(anomaliesOnly).catch(() => undefined)
      await loadSessions().catch(() => undefined)
    } catch (err) {
      setInjectError(errorMessage(err))
    } finally {
      setInjecting(false)
    }
  }

  const submitFeedback = async (feedback: 'safe_false_alarm' | 'dismissed') => {
    if (!selected) return
    setFeedbackBusy(true)
    try {
      const updated = await api.post<SensorEventOut>(`/api/sensors/events/${selected.public_id}/feedback`, { feedback })
      setSelected(updated)
      setEvents((current) => current.map((entry) => (entry.public_id === updated.public_id ? updated : entry)))
      notify(
        feedback === 'safe_false_alarm'
          ? 'Thanks — marked safe / false alarm. Auto-escalation is suppressed briefly for this session.'
          : 'Feedback recorded. You can still create an incident manually if you need help.',
        'success',
      )
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setFeedbackBusy(false)
    }
  }

  const liveAllowed = Boolean(settings?.sensor_monitoring_consent)
  const gpsAllowed = Boolean(settings?.location_permission_ack)
  const activeSession = session?.status === 'active' ? session : null
  const assessment = selected?.explanation?.assessment
  const reasons = assessment?.reasons ?? []
  const filters = assessment?.applied_filters ?? []
  const contributions = assessment?.contributions ?? []
  const alertToneClass = alert?.level === 'danger' ? 'danger' : alert?.level === 'warning' ? 'warn' : 'info'

  return (
    <div className="page">
      <PageHeader
        eyebrow="Protect · sensor fusion"
        title="Live Monitor"
        subtitle="Accelerometer, gyroscope and optional GPS windows are classified for crash-like motion. A single unusual motion never declares an accident — you confirm."
        actions={
          <Link to="/rider" className="btn btn-secondary btn-md">
            <Icon name="rider" size={16} />
            <span>Consent & safety settings</span>
          </Link>
        }
      />

      {loading ? (
        <LoadingBlock label="Loading monitoring sessions…" />
      ) : error && !session ? (
        <ErrorBlock message={error} onRetry={() => void loadAll()} />
      ) : (
        <>
          <div className="grid-2">
            <Card
              title="Monitoring session"
              subtitle={activeSession ? 'A session is active. Windows sent to it update the counters below.' : 'Start a session, then inject a synthetic window or capture live sensor data.'}
            >
              {activeSession ? (
                <div className="session-active">
                  <div className="session-head">
                    <div>
                      <span className="eyebrow">Session active</span>
                      <div className="session-id mono">{activeSession.session_id}</div>
                    </div>
                    <Badge tone={activeSession.source === 'live' ? 'info' : 'sim'} dot>
                      {activeSession.source === 'live' ? 'Live sensors' : 'Simulation'}
                    </Badge>
                  </div>
                  <div className="snapshot-facts">
                    <div>
                      <span className="fact-value">{activeSession.window_count}</span>
                      <span className="fact-label">windows</span>
                    </div>
                    <div>
                      <span className="fact-value">{activeSession.anomaly_count}</span>
                      <span className="fact-label">anomalies</span>
                    </div>
                    <div>
                      <span className="fact-value">{activeSession.event_count}</span>
                      <span className="fact-label">events</span>
                    </div>
                    <div>
                      <span className="fact-value small-value">{TRAVEL_MODE_LABELS[activeSession.mode] ?? activeSession.mode}</span>
                      <span className="fact-label">mode</span>
                    </div>
                  </div>
                  <p className="muted small">
                    Started {fmtDateTime(activeSession.started_at)}
                    {activeSession.last_lat !== null && activeSession.last_lat !== undefined
                      ? ` · last position ${activeSession.last_lat.toFixed(4)}, ${activeSession.last_lon?.toFixed(4)}`
                      : ' · no GPS position yet'}
                  </p>
                  {activeSession.source === 'live' && (
                    <div className="callout callout-info compact">
                      <Icon name="info" size={16} />
                      <div>
                        {capturing ? (
                          <span>Live capture is running in this tab. Keep the page open (screen may be on) while riding as a passenger. {gpsAllowed ? 'GPS is attached when available.' : 'Location sharing is not acknowledged, so windows are sent without GPS.'}</span>
                        ) : (
                          <span>
                            This live session is active but capture is not running in this tab. Start capture to stream DeviceMotion windows; on desktop browsers without motion sensors, use simulated windows instead.
                          </span>
                        )}
                      </div>
                    </div>
                  )}
                  <div className="row gap wrap">
                    {activeSession.source === 'live' && !capturing && (
                      <Button variant="primary" icon="pulse" onClick={() => void beginLiveCapture(activeSession.session_id)}>
                        {activeSession.window_count > 0 ? 'Resume live capture' : 'Start live capture'}
                      </Button>
                    )}
                    <Button variant="danger" icon="stop" loading={sessionBusy} onClick={() => void stopSession()}>
                      Stop session
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="stack">
                  <div className="form-grid">
                    <label className="field">
                      <span>Travel mode</span>
                      <select className="select" value={mode} onChange={(e) => setMode(e.target.value)} disabled={sessionBusy}>
                        {TRAVEL_MODES.map((option) => (
                          <option key={option.value} value={option.value}>
                            {option.label}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="field">
                      <span>Data source</span>
                      <select className="select" value={source} onChange={(e) => setSource(e.target.value as 'live' | 'simulation')} disabled={sessionBusy}>
                        <option value="simulation">Simulation (synthetic windows)</option>
                        <option value="live" disabled={!liveAllowed}>
                          Live sensors {liveAllowed ? '' : '— consent needed'}
                        </option>
                      </select>
                    </label>
                  </div>
                  {source === 'live' && (
                    <div className={`callout compact ${liveAllowed ? 'callout-neutral' : 'callout-warn'}`}>
                      <Icon name={liveAllowed ? 'info' : 'alert'} size={16} />
                      <div>
                        {liveAllowed ? (
                          <span>
                            Live source requires accelerometer/gyroscope access from this browser (tap the motion-permission prompt if shown) and HTTPS or localhost. {gpsAllowed ? 'GPS is acknowledged and will be attached to windows.' : 'Location sharing is not acknowledged — live windows are still sent, without GPS. You can enable it in Rider Safety.'}
                          </span>
                        ) : (
                          <span>
                            Live sessions need <strong>sensor monitoring consent</strong>. Enable it in <Link to="/rider">Rider Safety</Link>, or choose Simulation. Demo accounts rider@ and priya@ already have consent.
                          </span>
                        )}
                      </div>
                    </div>
                  )}
                  {sessionError && (
                    <div className="form-error" role="alert">
                      <Icon name="alert" size={16} />
                      <span>{sessionError}</span>
                    </div>
                  )}
                  <div className="row gap wrap">
                    <Button variant="primary" icon="play" loading={sessionBusy} disabled={source === 'live' && !liveAllowed} onClick={() => void startSession()}>
                      Start session
                    </Button>
                    <span className="muted small">Sessions stay open until stopped. You can leave this page and come back.</span>
                  </div>
                </div>
              )}
            </Card>

            <Card
              title="Latest alert"
              subtitle={lastEvent ? `Most recent window ${lastEvent.public_id} · ${timeAgo(lastEvent.timestamp)}` : 'Alerts appear here after a window is evaluated.'}
            >
              {alert ? (
                <div className={`sensor-alert alert-${alertToneClass}`} role="status">
                  <div className="sensor-alert-head">
                    <span className="sensor-alert-icon">
                      <Icon name={alert.level === 'danger' ? 'alert' : alert.level === 'warning' ? 'near' : 'info'} size={22} />
                    </span>
                    <div>
                      <div className="sensor-alert-title">{alert.title}</div>
                      <div className="sensor-alert-level">Level: {alert.level}</div>
                    </div>
                  </div>
                  <p>{alert.message}</p>
                  <div className="row gap wrap">
                    {alert.requires_confirmation && alert.incident_public_id && (
                      <Link to={`/emergency?focus=${alert.incident_public_id}`} className="btn btn-danger btn-sm">
                        <Icon name="alert" size={14} />
                        <span>Open {alert.incident_public_id} & confirm</span>
                      </Link>
                    )}
                    <a href={`tel:${alert.call_emergency_number}`} className="btn btn-warn btn-sm">
                      <Icon name="phone" size={14} />
                      <span>Call {alert.call_emergency_number}</span>
                    </a>
                  </div>
                </div>
              ) : lastEvent ? (
                <div className="sensor-calm">
                  <span className="empty-icon success">
                    <Icon name="check" size={18} />
                  </span>
                  <div>
                    <strong>No alert raised for this window</strong>
                    <p className="muted small">
                      Classification: {CLASSIFICATION_LABELS[lastEvent.classification] ?? lastEvent.classification} · suspicion {pct(lastEvent.suspicion_score, 0)} ({levelLabel(lastEvent.suspicion_level)}).
                      {lastEvent.classification === 'normal' ? ' This looks like a routine riding window.' : ' Non-impact motion is explained without declaring an accident.'}
                    </p>
                  </div>
                </div>
              ) : (
                <EmptyState
                  icon="pulse"
                  title="No window evaluated yet"
                  hint="Start a session and inject a simulated window below, or run a live capture. Desktop browsers without motion sensors should use simulated windows."
                />
              )}
              {incident && (
                <div className="incident-mini">
                  <div className="row between wrap gap">
                    <div>
                      <span className="eyebrow">Incident created — awaiting human confirmation</span>
                      <div className="incident-mini-id mono">{incident.public_id}</div>
                    </div>
                    <Badge tone={incident.priority === 'P1' ? 'danger' : 'warn'} dot>
                      {incident.priority} · {incident.status.replace(/_/g, ' ')}
                    </Badge>
                  </div>
                  <p className="muted small">
                    Trigger: {incident.trigger.replace(/_/g, ' ')} · suspicion {incident.suspicion_score !== null && incident.suspicion_score !== undefined ? pct(incident.suspicion_score, 0) : '—'} · dispatch is simulated until you confirm.
                  </p>
                  <Link to={`/emergency?focus=${incident.public_id}`} className="btn btn-secondary btn-sm">
                    Open incident workflow
                  </Link>
                </div>
              )}
              {queue.some((item) => item.kind === 'sensor_window') && (
                <p className="muted small">A live sensor window is queued offline. Use the queued chip in the top bar to sync it later.</p>
              )}
            </Card>
          </div>

          <Card
            title="Inject a synthetic window"
            subtitle="Synthetic windows come from the backend generator so demos are reproducible. No real recording is used."
          >
            <div className="inject-grid">
              <div className="stack">
                <div className="form-grid">
                  <label className="field">
                    <span>Window kind</span>
                    <select className="select" value={kind} onChange={(e) => setKind(e.target.value)} disabled={injecting}>
                      {WINDOW_KINDS.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label} — {option.hint}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="field">
                    <span>Seed</span>
                    <input
                      className="input"
                      type="number"
                      min={0}
                      max={100000}
                      value={Number.isNaN(seed) ? '' : seed}
                      onChange={(e) => setSeed(e.target.value === '' ? Number.NaN : Number(e.target.value))}
                      disabled={injecting}
                    />
                  </label>
                </div>
                <div className="callout callout-neutral compact">
                  <Icon name="info" size={16} />
                  <div>
                    <strong>{windowLabel(kind)}:</strong> {windowHint(kind)}.{' '}
                    {kind === 'unusual_motion' && 'A single unusual window should ask you to confirm your safety without creating an incident. '}
                    {kind === 'crash_impact' && 'A strong impact-like pattern with immobility creates a P1 incident awaiting your confirmation; dispatch stays simulated until confirmed. '}
                    {kind === 'normal' && 'A routine window should produce no alert. '}
                    {kind === 'pothole_jolt' && 'A short jolt is capped low — potholes should not trigger crash alerts. '}
                    {kind === 'device_drop' && 'A dropped phone is filtered as non-crash motion. '}
                    {kind === 'hard_braking' && 'Braking without impact is explained as non-impact motion. '}
                    {kind === 'harsh_cornering' && 'Cornering lean is explained as non-impact motion. '}
                    Every result is shown in the alert panel and event log.
                  </div>
                </div>
                {injectError && (
                  <div className="form-error" role="alert">
                    <Icon name="alert" size={16} />
                    <span>{injectError}</span>
                  </div>
                )}
                <div className="row gap wrap">
                  <Button variant="warn" icon="play" loading={injecting} disabled={!online || !Number.isInteger(seed) || seed < 0 || seed > 100000} onClick={() => void injectWindow()}>
                    Inject window
                  </Button>
                  {!activeSession && <span className="muted small">No active session — a new simulation session starts automatically.</span>}
                  {!online && <Badge tone="warn">Offline — injection paused</Badge>}
                </div>
              </div>

              <div className="template-box">
                <span className="eyebrow">Template preview</span>
                {templateLoading ? (
                  <div className="muted small">Generating synthetic template…</div>
                ) : template ? (
                  <>
                    <div className="template-title">
                      {windowLabel(template.kind)} <span className="muted mono">seed {template.seed}</span>
                    </div>
                    <div className="snapshot-facts">
                      <div>
                        <span className="fact-value">{template.samples.length}</span>
                        <span className="fact-label">samples (5 s)</span>
                      </div>
                      <div>
                        <span className="fact-value">{template.prev_speed_kmh.toFixed(0)} → {template.speed_kmh.toFixed(0)}</span>
                        <span className="fact-label">speed km/h</span>
                      </div>
                      <div>
                        <span className="fact-value">
                          {template.post_immobility_s !== null && template.post_immobility_s !== undefined ? `${template.post_immobility_s.toFixed(1)} s` : '—'}
                        </span>
                        <span className="fact-label">post immobility</span>
                      </div>
                    </div>
                    <p className="muted small">{template.note}</p>
                    <details className="details">
                      <summary>Detail & disclaimer</summary>
                      <p className="muted small">{template.disclaimer}</p>
                      <p className="muted small mono">samples[0] ax, ay, az: {template.samples[0].ax}, {template.samples[0].ay}, {template.samples[0].az}</p>
                    </details>
                  </>
                ) : (
                  <div className="muted small">Enter a seed from 0 to 100000 to preview a template.</div>
                )}
              </div>
            </div>
          </Card>

          <div className="layout-split">
            <Card
              title="Evaluated windows"
              subtitle={`${eventsTotal} event${eventsTotal === 1 ? '' : 's'} stored for your account. Click one to inspect or give feedback.`}
              actions={
                <div className="row gap">
                  <label className="check">
                    <input type="checkbox" checked={anomaliesOnly} onChange={(e) => setAnomaliesOnly(e.target.checked)} />
                    <span>Anomalies only</span>
                  </label>
                  <Button size="sm" variant="ghost" icon="refresh" onClick={() => void fetchEvents(anomaliesOnly)}>
                    Refresh
                  </Button>
                </div>
              }
            >
              {events.length === 0 ? (
                <EmptyState
                  icon="pulse"
                  title={anomaliesOnly ? 'No anomaly-flagged windows' : 'No sensor windows yet'}
                  hint={anomaliesOnly ? 'Uncheck “Anomalies only” to see routine windows.' : 'Inject a synthetic window above or run the s4-crash-workflow demo. For live capture you need a device with motion sensors.'}
                />
              ) : (
                <div className="event-list" role="list">
                  {events.map((event) => (
                    <button
                      type="button"
                      role="listitem"
                      key={event.public_id}
                      className={`event-row ${selected?.public_id === event.public_id ? 'selected' : ''}`}
                      onClick={() => setSelected(event)}
                    >
                      <span className={`event-dot dot-${suspicionTone(event.suspicion_level)}`} aria-hidden="true" />
                      <span className="event-main">
                        <span className="event-title">
                          {CLASSIFICATION_LABELS[event.classification] ?? event.classification}
                          {event.is_anomaly && <span className="event-flag">anomaly</span>}
                          {event.incident_public_id && <span className="event-flag danger">{event.incident_public_id}</span>}
                          {event.user_feedback && <span className="event-flag ok">{event.user_feedback === 'safe_false_alarm' ? 'marked safe' : 'dismissed'}</span>}
                        </span>
                        <span className="event-sub">
                          {timeAgo(event.timestamp)} · {event.source === 'simulation' ? 'simulation' : 'live'} · {event.sample_count} samples · peak {event.accel_peak_g.toFixed(1)} g
                        </span>
                      </span>
                      <span className="event-score">
                        <strong>{pct(event.suspicion_score, 0)}</strong>
                        <span className={`mini-level level-${suspicionTone(event.suspicion_level)}`}>{levelLabel(event.suspicion_level)}</span>
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </Card>

            <Card
              title="Window inspector"
              subtitle={selected ? `${selected.public_id} · ${fmtDateTime(selected.timestamp)}` : 'Select an evaluated window from the list.'}
            >
              {!selected ? (
                <EmptyState icon="info" title="Nothing selected" hint="Pick an event from the evaluated windows list to see the classifier's reasoning, signals and feedback controls." />
              ) : (
                <div className="stack">
                  <div className="inspector-head">
                    <div>
                      <div className="inspector-class">{CLASSIFICATION_LABELS[selected.classification] ?? selected.classification}</div>
                      <div className="muted small">
                        {selected.sample_count} samples · {selected.duration_ms} ms · source {selected.source} · {selected.location_source.replace(/_/g, ' ')}
                      </div>
                    </div>
                    <div className="inspector-score">
                      <strong>{pct(selected.suspicion_score, 1)}</strong>
                      <Badge tone={suspicionTone(selected.suspicion_level)}>{levelLabel(selected.suspicion_level)} suspicion</Badge>
                    </div>
                  </div>
                  <Meter value={selected.suspicion_score * 100} tone={suspicionTone(selected.suspicion_level)} label="Suspicion score" />

                  <div className="chips">
                    <span className="chip">Accel peak {selected.accel_peak_g.toFixed(2)} g</span>
                    <span className="chip">Gyro peak {selected.gyro_peak_dps.toFixed(0)} °/s</span>
                    <span className="chip">Speed {selected.speed_kmh !== null && selected.speed_kmh !== undefined ? `${selected.speed_kmh.toFixed(0)} km/h` : 'n/a'}</span>
                    <span className="chip">Speed drop {selected.speed_drop_kmh !== null && selected.speed_drop_kmh !== undefined ? `${selected.speed_drop_kmh.toFixed(1)} km/h` : 'n/a'}</span>
                    <span className="chip">Anomaly {selected.is_anomaly ? 'flagged' : 'not flagged'} ({selected.anomaly_score.toFixed(0)}/100)</span>
                    <span className="chip">GPS {selected.latitude !== null && selected.latitude !== undefined ? `${selected.latitude.toFixed(4)}, ${selected.longitude?.toFixed(4)}` : 'unavailable'}</span>
                  </div>

                  {selected.needs_confirmation && (
                    <div className="callout callout-warn compact">
                      <Icon name="alert" size={16} />
                      <div>
                        This window <strong>needs confirmation</strong>
                        {selected.incident_public_id ? (
                          <>
                            {' '}— incident <Link to={`/emergency?focus=${selected.incident_public_id}`} className="mono">{selected.incident_public_id}</Link> is awaiting your response.
                          </>
                        ) : (
                          ' (no incident was auto-created). If you are safe, mark it as a false alarm; if you need help, create an incident from the Emergency desk or call 112.'
                        )}
                      </div>
                    </div>
                  )}

                  {reasons.length > 0 && (
                    <div>
                      <h3 className="mini-head">Why the model reached this view</h3>
                      <ul className="reason-list">
                        {reasons.map((reason, index) => (
                          <li key={index} className={`reason reason-${reason.type}`}>
                            <span className="reason-type">{reason.type}</span>
                            <span>{reason.text}</span>
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {filters.length > 0 && (
                    <div>
                      <h3 className="mini-head">False-positive filters applied</h3>
                      <div className="chips">
                        {filters.map((filter) => (
                          <span className="chip mono" key={filter}>
                            {filter}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {contributions.length > 0 && (
                    <details className="details">
                      <summary>Model contributions ({contributions.length})</summary>
                      <div className="contrib-list">
                        {contributions.map((item) => (
                          <div className="contrib-row" key={item.feature}>
                            <span>{item.label}</span>
                            <span className="mono">
                              {item.value.toFixed(2)} · {item.logit_contribution >= 0 ? '+' : ''}
                              {item.logit_contribution.toFixed(2)}
                            </span>
                          </div>
                        ))}
                      </div>
                          <p className="muted small">Positive logit contributions push suspicion up; negative ones pull it down. {assessment?.model_version ? `Model ${assessment.model_version} (${assessment.mode}).` : ''}</p>
                    </details>
                  )}

                  <p className="muted small">{assessment?.disclaimer ?? selected.explanation?.disclaimer ?? 'Sensor readings can be inaccurate and are not a diagnosis.'}</p>

                  <div className="feedback-row">
                    {selected.user_feedback ? (
                      <span className="muted small">
                        Your feedback: <strong>{selected.user_feedback === 'safe_false_alarm' ? 'Safe — false alarm' : 'Dismissed'}</strong>
                      </span>
                    ) : (
                      <>
                        <Button size="sm" variant="secondary" icon="check" loading={feedbackBusy} onClick={() => void submitFeedback('safe_false_alarm')}>
                          I'm safe — false alarm
                        </Button>
                        <Button size="sm" variant="ghost" loading={feedbackBusy} onClick={() => void submitFeedback('dismissed')}>
                          Dismiss
                        </Button>
                      </>
                    )}
                    {selected.incident_public_id && (
                      <Link to={`/emergency?focus=${selected.incident_public_id}`} className="btn btn-danger btn-sm">
                        Open incident
                      </Link>
                    )}
                  </div>
                </div>
              )}
            </Card>
          </div>

          <Card title="Recent sessions" subtitle="Your latest monitoring sessions. Seeded sessions may be empty until windows are injected.">
            {recentSessions.length === 0 ? (
              <EmptyState icon="history" title="No sessions yet" hint="Start a simulation session above to get going." />
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Session</th>
                      <th>Source</th>
                      <th>Mode</th>
                      <th>Started</th>
                      <th>Windows</th>
                      <th>Anomalies</th>
                      <th>Events</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {recentSessions.map((entry) => (
                      <tr key={entry.session_id}>
                        <td className="mono small">{entry.session_id}</td>
                        <td>
                          <Badge tone={entry.source === 'live' ? 'info' : 'sim'}>{entry.source}</Badge>
                        </td>
                        <td className="small">{TRAVEL_MODE_LABELS[entry.mode] ?? entry.mode}</td>
                        <td className="small">{fmtDateTime(entry.started_at)}</td>
                        <td>{entry.window_count}</td>
                        <td>{entry.anomaly_count}</td>
                        <td>{entry.event_count}</td>
                        <td>
                          <Badge tone={entry.status === 'active' ? 'success' : 'neutral'} dot>
                            {entry.status}
                          </Badge>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Card>
        </>
      )}
    </div>
  )
}
