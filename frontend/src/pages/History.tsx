import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useOffline } from '../context/OfflineContext'
import {
  api,
  errorMessage,
  type HazardListOut,
  type IncidentListOut,
  type NearMissListOut,
  type SensorEventListOut,
  type SessionListOut,
} from '../lib/client'
import {
  CLASSIFICATION_LABELS,
  fmtDateTime,
  HAZARD_TYPE_LABELS,
  INCIDENT_STATUS_LABELS,
  incidentStatusTone,
  INVOLVED_PARTY_LABELS,
  NEAR_MISS_CONTEXT_LABELS,
  PATTERN_LABELS,
  pct,
  PRIORITY_LABELS,
  REPORT_STATUS_LABELS,
  reportStatusTone,
  SEVERITY_LABELS,
  timeAgo,
  TRAVEL_MODE_LABELS,
  TRIGGER_LABELS,
} from '../lib/format'
import { Icon } from '../components/Icons'
import { Badge, Button, Card, EmptyState, ErrorBlock, LoadingBlock, PageHeader, StatCard, Tabs } from '../components/ui'

type HistoryTab = 'hazards' | 'near_misses' | 'incidents' | 'sessions' | 'events'

interface HistoryData {
  hazards: HazardListOut | null
  nearMisses: NearMissListOut | null
  incidents: IncidentListOut | null
  sessions: SessionListOut | null
  events: SensorEventListOut | null
}

export function HistoryPage() {
  const { queue, online, flushing, flush, remove } = useOffline()
  const [tab, setTab] = useState<HistoryTab>('hazards')
  const [data, setData] = useState<HistoryData>({ hazards: null, nearMisses: null, incidents: null, sessions: null, events: null })
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async (silent = false) => {
    if (silent) setRefreshing(true)
    else setLoading(true)
    setError(null)
    try {
      const [hazards, nearMisses, incidents, sessions, events] = await Promise.all([
        api.get<HazardListOut>('/api/reports?mine=true&limit=100'),
        api.get<NearMissListOut>('/api/near-miss?mine=true&limit=100'),
        api.get<IncidentListOut>('/api/incidents?mine=true&limit=100'),
        api.get<SessionListOut>('/api/sensors/sessions?mine=true&limit=100'),
        api.get<SensorEventListOut>('/api/sensors/events?mine=true&limit=100'),
      ])
      setData({ hazards, nearMisses, incidents, sessions, events })
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
      setRefreshing(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const tabs = [
    { id: 'hazards', label: 'Hazard reports', count: data.hazards?.total },
    { id: 'near_misses', label: 'Near-misses', count: data.nearMisses?.total },
    { id: 'incidents', label: 'Incidents', count: data.incidents?.total },
    { id: 'sessions', label: 'Sensor sessions', count: data.sessions?.total },
    { id: 'events', label: 'Sensor events', count: data.events?.total },
  ]

  const severityTone = (severity: string) => (severity === 'high' ? 'danger' : severity === 'medium' ? 'warn' : 'info')

  return (
    <div className="page">
      <PageHeader
        eyebrow="Your activity"
        title="My History"
        subtitle="Everything you have reported, monitored and triggered in this demo workspace — plus anything still waiting in your offline queue."
        actions={
          <>
            <Link to="/settings" className="btn btn-secondary btn-md">
              <Icon name="download" size={16} />
              <span>Export my data</span>
            </Link>
            <Button variant="primary" icon="refresh" loading={refreshing} onClick={() => void load(true)}>
              Refresh
            </Button>
          </>
        }
      />

      {queue.length > 0 && (
        <Card
          title={`Offline queue · ${queue.length} item${queue.length === 1 ? '' : 's'}`}
          subtitle="These submissions live only in this browser until they sync. Keep this device until you see them appear in the lists below."
          actions={
            <Button size="sm" variant="primary" icon="refresh" loading={flushing} disabled={!online} onClick={() => void flush()}>
              Sync now
            </Button>
          }
        >
          <div className="stack">
            {queue.map((item) => (
              <div className="queue-item" key={item.id}>
                <div>
                  <strong>{item.label}</strong>
                  <div className="muted small">
                    {item.kind.replace('_', ' ')} · queued {timeAgo(new Date(item.createdAt).toISOString())}
                    {item.attempts > 0 ? ` · ${item.attempts} failed attempt${item.attempts === 1 ? '' : 's'}` : ''}
                    {!online ? ' · offline' : ''}
                  </div>
                  {item.lastError && <div className="field-error-text">{item.lastError}</div>}
                </div>
                <button type="button" className="icon-btn" onClick={() => remove(item.id)} aria-label={`Remove ${item.label}`}>
                  <Icon name="trash" size={16} />
                </button>
              </div>
            ))}
          </div>
        </Card>
      )}

      <div className="stat-grid stat-grid-5">
        <StatCard label="Hazard reports" value={data.hazards?.total ?? '—'} icon="alert" />
        <StatCard label="Near-misses" value={data.nearMisses?.total ?? '—'} icon="near" />
        <StatCard label="Incidents" value={data.incidents?.total ?? '—'} icon="phone" />
        <StatCard label="Sensor sessions" value={data.sessions?.total ?? '—'} icon="pulse" />
        <StatCard label="Sensor windows" value={data.events?.total ?? '—'} icon="pulse" />
      </div>

      {loading ? (
        <LoadingBlock label="Loading your history…" />
      ) : error ? (
        <ErrorBlock message={error} onRetry={() => void load()} />
      ) : (
        <Card title="Activity log" subtitle="Newest first. Rejected reports remain visible to you so you can see moderation decisions.">
          <Tabs tabs={tabs} active={tab} onChange={(id) => setTab(id as HistoryTab)} />

          {tab === 'hazards' && (
            data.hazards && data.hazards.items.length === 0 ? (
              <EmptyState icon="alert" title="No hazard reports yet" hint="Report a pothole, broken streetlight or unsafe crossing to strengthen the map." action={<Link to="/report" className="btn btn-primary btn-sm">Report a hazard</Link>} />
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
                    {data.hazards?.items.map((item) => (
                      <tr key={item.public_id}>
                        <td className="mono small">{item.public_id}</td>
                        <td>{HAZARD_TYPE_LABELS[item.type] ?? item.type}</td>
                        <td><Badge tone={severityTone(item.severity)}>{SEVERITY_LABELS[item.severity] ?? item.severity}</Badge></td>
                        <td>{item.location_text}</td>
                        <td className="small">{item.segment_name ?? '—'}</td>
                        <td>
                          <Badge tone={reportStatusTone(item.status)}>{REPORT_STATUS_LABELS[item.status] ?? item.status}</Badge>
                          {item.corroboration_count > 0 && <div className="muted small">+{item.corroboration_count} corroborations</div>}
                        </td>
                        <td className="small" title={fmtDateTime(item.created_at)}>{timeAgo(item.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          )}

          {tab === 'near_misses' && (
            data.nearMisses && data.nearMisses.items.length === 0 ? (
              <EmptyState icon="near" title="No near-misses logged yet" hint="Recording a close call helps identify dangerous patterns before they cause harm." action={<Link to="/near-miss" className="btn btn-primary btn-sm">Log a near-miss</Link>} />
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Report</th>
                      <th>Pattern</th>
                      <th>Context</th>
                      <th>Severity</th>
                      <th>Location</th>
                      <th>Status</th>
                      <th>When</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.nearMisses?.items.map((item) => (
                      <tr key={item.public_id}>
                        <td className="mono small">{item.public_id}</td>
                        <td>
                          {item.pattern ? (
                            <>
                              <Badge tone="info">{PATTERN_LABELS[item.pattern] ?? item.pattern}</Badge>
                              {item.pattern_confidence !== null && item.pattern_confidence !== undefined && <div className="muted small">{pct(item.pattern_confidence, 0)} confidence</div>}
                            </>
                          ) : '—'}
                        </td>
                        <td className="small">
                          {NEAR_MISS_CONTEXT_LABELS[item.context] ?? item.context}
                          <div className="muted">with {INVOLVED_PARTY_LABELS[item.involved_party] ?? item.involved_party}</div>
                        </td>
                        <td><Badge tone={severityTone(item.severity)}>{SEVERITY_LABELS[item.severity] ?? item.severity}</Badge></td>
                        <td>{item.location_text}</td>
                        <td><Badge tone={reportStatusTone(item.status)}>{REPORT_STATUS_LABELS[item.status] ?? item.status}</Badge></td>
                        <td className="small" title={fmtDateTime(item.created_at)}>{timeAgo(item.created_at)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          )}

          {tab === 'incidents' && (
            data.incidents && data.incidents.items.length === 0 ? (
              <EmptyState icon="phone" title="No incidents on your account" hint="Incidents are created when you report one manually or when sensor fusion flags crash-like motion and awaits your confirmation." />
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Incident</th>
                      <th>Priority</th>
                      <th>Status</th>
                      <th>Trigger</th>
                      <th>Location</th>
                      <th>Created</th>
                      <th />
                    </tr>
                  </thead>
                  <tbody>
                    {data.incidents?.items.map((incident) => (
                      <tr key={incident.public_id}>
                        <td className="mono small">{incident.public_id}</td>
                        <td><Badge tone={incident.priority === 'P1' ? 'danger' : incident.priority === 'P2' ? 'high' : incident.priority === 'P3' ? 'warn' : 'neutral'}>{PRIORITY_LABELS[incident.priority] ?? incident.priority}</Badge></td>
                        <td><Badge tone={incidentStatusTone(incident.status)} dot>{INCIDENT_STATUS_LABELS[incident.status] ?? incident.status}</Badge></td>
                        <td className="small">{TRIGGER_LABELS[incident.trigger] ?? incident.trigger}</td>
                        <td className="small">{incident.location_text}</td>
                        <td className="small" title={fmtDateTime(incident.created_at)}>{timeAgo(incident.created_at)}</td>
                        <td>
                          <Link to={`/emergency?focus=${incident.public_id}`} className="btn btn-secondary btn-sm">Open</Link>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          )}

          {tab === 'sessions' && (
            data.sessions && data.sessions.items.length === 0 ? (
              <EmptyState icon="pulse" title="No monitoring sessions yet" hint="Start a simulation or live session in Live Monitor." action={<Link to="/monitor" className="btn btn-primary btn-sm">Open Live Monitor</Link>} />
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Session</th>
                      <th>Source</th>
                      <th>Mode</th>
                      <th>Status</th>
                      <th>Started</th>
                      <th>Ended</th>
                      <th>Windows</th>
                      <th>Anomalies</th>
                      <th>Events</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.sessions?.items.map((session) => (
                      <tr key={session.session_id}>
                        <td className="mono small">{session.session_id}</td>
                        <td><Badge tone={session.source === 'live' ? 'info' : 'sim'}>{session.source}</Badge></td>
                        <td className="small">{TRAVEL_MODE_LABELS[session.mode] ?? session.mode}</td>
                        <td><Badge tone={session.status === 'active' ? 'success' : 'neutral'} dot>{session.status}</Badge></td>
                        <td className="small">{fmtDateTime(session.started_at)}</td>
                        <td className="small">{session.ended_at ? fmtDateTime(session.ended_at) : '—'}</td>
                        <td>{session.window_count}</td>
                        <td>{session.anomaly_count}</td>
                        <td>{session.event_count}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          )}

          {tab === 'events' && (
            data.events && data.events.items.length === 0 ? (
              <EmptyState icon="pulse" title="No sensor windows yet" hint="Windows are evaluated when you inject a simulated template or run live capture." action={<Link to="/monitor" className="btn btn-primary btn-sm">Open Live Monitor</Link>} />
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Window</th>
                      <th>Classification</th>
                      <th>Suspicion</th>
                      <th>Anomaly</th>
                      <th>Incident</th>
                      <th>Source</th>
                      <th>Captured</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.events?.items.map((event) => (
                      <tr key={event.public_id}>
                        <td className="mono small">{event.public_id}</td>
                        <td>
                          {CLASSIFICATION_LABELS[event.classification] ?? event.classification}
                          {event.user_feedback && <div className="muted small">{event.user_feedback === 'safe_false_alarm' ? 'marked safe' : 'dismissed'}</div>}
                        </td>
                        <td>
                          <strong>{pct(event.suspicion_score, 0)}</strong>
                          <div className="muted small">{event.suspicion_level.replace('_', ' ')}</div>
                        </td>
                        <td>{event.is_anomaly ? <Badge tone="warn">yes</Badge> : <span className="muted small">no</span>}</td>
                        <td>{event.incident_public_id ? <Link to={`/emergency?focus=${event.incident_public_id}`} className="mono small">{event.incident_public_id}</Link> : '—'}</td>
                        <td><Badge tone={event.source === 'live' ? 'info' : 'sim'}>{event.source}</Badge></td>
                        <td className="small" title={fmtDateTime(event.timestamp)}>{timeAgo(event.timestamp)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )
          )}
        </Card>
      )}
    </div>
  )
}
