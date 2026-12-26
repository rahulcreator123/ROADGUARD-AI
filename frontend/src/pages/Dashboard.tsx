import { useCallback, useEffect, useMemo, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../context/ToastContext'
import { api, errorMessage } from '../lib/client'
import type { DemoRunOut, DemoScenarioInfo, IncidentListOut, NotificationListOut, SegmentListOut } from '../lib/client'
import { INCIDENT_STATUS_LABELS, LEVEL_LABELS, PRIORITY_LABELS, round1, scoreLevel, timeAgo } from '../lib/format'
import { Icon } from '../components/Icons'
import { Badge, Button, Card, EmptyState, ErrorBlock, LoadingBlock, Meter, PageHeader, ScoreRing, StatCard } from '../components/ui'

const ACTIVE_STATUSES = new Set(['awaiting_confirmation', 'confirmed', 'escalated_simulated'])

function layerTone(layer: string): 'info' | 'warn' | 'danger' | 'neutral' {
  if (layer === 'PREVENT') return 'info'
  if (layer === 'PROTECT') return 'warn'
  if (layer === 'RESCUE') return 'danger'
  return 'neutral'
}

export function DashboardPage() {
  const { user, settings } = useAuth()
  const { notify } = useToast()
  const navigate = useNavigate()
  const [segments, setSegments] = useState<SegmentListOut | null>(null)
  const [incidents, setIncidents] = useState<IncidentListOut | null>(null)
  const [notifications, setNotifications] = useState<NotificationListOut | null>(null)
  const [scenarios, setScenarios] = useState<DemoScenarioInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [running, setRunning] = useState<string | null>(null)
  const [runResult, setRunResult] = useState<DemoRunOut | null>(null)

  const load = useCallback(async () => {
    setError(null)
    try {
      const [seg, inc, notif, scen] = await Promise.all([
        api.get<SegmentListOut>('/api/risk/segments'),
        api.get<IncidentListOut>('/api/incidents?mine=true&limit=10'),
        api.get<NotificationListOut>('/api/notifications?limit=6'),
        api.get<DemoScenarioInfo[]>('/api/demo/scenarios'),
      ])
      setSegments(seg)
      setIncidents(inc)
      setNotifications(notif)
      setScenarios(scen)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const sorted = useMemo(
    () => (segments ? [...segments.items].sort((a, b) => b.risk.score - a.risk.score) : []),
    [segments],
  )

  const myActive = useMemo(
    () => (incidents ? incidents.items.filter((item) => ACTIVE_STATUSES.has(item.status)) : []),
    [incidents],
  )

  const runScenario = async (scenarioId: string) => {
    setRunning(scenarioId)
    setRunResult(null)
    try {
      const result = await api.post<DemoRunOut>(`/api/demo/run/${scenarioId}`)
      setRunResult(result)
      notify(`${result.title} — demo evidence injected.`, 'success')
      await load()
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setRunning(null)
    }
  }

  if (loading && !segments) return <LoadingBlock label="Loading your road-safety overview…" />
  if (error && !segments) return <ErrorBlock message={error} onRetry={() => void load()} />

  const avgScore = segments?.summary?.average_score ?? 0
  const avgLevel = scoreLevel(avgScore)
  const highCritical = (segments?.summary?.by_level?.high ?? 0) + (segments?.summary?.by_level?.critical ?? 0)
  const rising = segments?.summary?.rising_segments ?? 0
  const hour = new Date().getHours()
  const greeting = hour < 12 ? 'Good morning' : hour < 17 ? 'Good afternoon' : 'Good evening'
  const firstName = user?.name?.split(' ')[0] ?? 'there'

  return (
    <div className="page">
      <PageHeader
        eyebrow="Command centre"
        title={`${greeting}, ${firstName}`}
        subtitle="Prevent. Protect. Rescue. Here is what the road network and your safety layer look like right now."
        actions={
          <>
            <Link to="/monitor" className="btn btn-secondary btn-md">
              <Icon name="pulse" size={16} />
              <span>Live Monitor</span>
            </Link>
            <Link to="/report" className="btn btn-primary btn-md">
              <Icon name="alert" size={16} />
              <span>Report hazard</span>
            </Link>
          </>
        }
      />

      {!settings?.sensor_monitoring_consent && (
        <div className="callout callout-info">
          <Icon name="info" size={18} />
          <div>
            <strong>Sensor monitoring is off for your account.</strong>
            <p>
              Live Monitor needs your explicit consent and a location-permission acknowledgement before using live motion or GPS.
              You can still run simulated windows and report hazards without it.
            </p>
          </div>
          <Link to="/rider" className="btn btn-secondary btn-sm">
            Review consent
          </Link>
        </div>
      )}

      <div className="stat-grid">
        <StatCard
          label="Network average risk"
          value={round1(avgScore)}
          hint={`${LEVEL_LABELS[avgLevel] ?? avgLevel} · composite 0–100 index across ${segments?.items.length ?? 0} segments`}
          icon="target"
          tone={avgLevel}
        />
        <StatCard
          label="High / critical segments"
          value={highCritical}
          hint={`${rising} segment${rising === 1 ? '' : 's'} rising since the last recompute`}
          icon="map"
          tone={highCritical > 0 ? 'high' : 'success'}
        />
        <StatCard
          label="Unread alerts"
          value={notifications?.unread ?? 0}
          hint="Simulated contact notifications and dispatch updates"
          icon="bell"
          tone={(notifications?.unread ?? 0) > 0 ? 'warn' : 'neutral'}
        />
        <StatCard
          label="Your active incidents"
          value={myActive.length}
          hint={myActive.length ? `${myActive[0].public_id} · ${INCIDENT_STATUS_LABELS[myActive[0].status] ?? myActive[0].status}` : 'No open incident workflows'}
          icon="phone"
          tone={myActive.length ? 'danger' : 'success'}
        />
      </div>

      <div className="grid-2 grid-wide-left">
        <Card
          title="District risk snapshot"
          subtitle="Composite index from heuristics + calibrated logistic prior. Not a validated crash probability."
          actions={
            <Link to="/map" className="btn btn-ghost btn-sm">
              <span>Open risk map</span>
              <Icon name="chevronRight" size={14} />
            </Link>
          }
        >
          {segments && (
            <>
              <div className="snapshot-top">
                <ScoreRing score={avgScore} level={avgLevel} size={164} stroke={13} label="Network average risk index" />
                <div className="snapshot-copy">
                  <p className="snapshot-lead">Average risk index across all monitored road segments.</p>
                  <div className="snapshot-facts">
                    <div>
                      <span className="fact-value">{segments.items.length}</span>
                      <span className="fact-label">road segments</span>
                    </div>
                    <div>
                      <span className="fact-value">{(segments.summary.by_level?.high ?? 0) + (segments.summary.by_level?.critical ?? 0)}</span>
                      <span className="fact-label">high or critical</span>
                    </div>
                    <div>
                      <span className="fact-value">{rising}</span>
                      <span className="fact-label">risk rising</span>
                    </div>
                  </div>
                  <p className="muted small">{segments.disclaimer}</p>
                </div>
              </div>

              <h3 className="mini-head">Highest-risk segments right now</h3>
              <div className="rank-list">
                {sorted.slice(0, 5).map((segment, index) => (
                  <button
                    key={segment.id}
                    type="button"
                    className="rank-item"
                    onClick={() => navigate(`/map?segment=${segment.code}`)}
                  >
                    <span className="rank-num">{index + 1}</span>
                    <span className="rank-main">
                      <span className="rank-name">
                        {segment.name} <span className="muted mono">{segment.code}</span>
                        {segment.risk.trend === 'rising' && <Icon name="arrowUp" size={13} className="trend-up" />}
                      </span>
                      <Meter value={segment.risk.score} tone={segment.risk.level} />
                    </span>
                    <span className="rank-score">
                      <strong>{segment.risk.score.toFixed(1)}</strong>
                      <Badge tone={segment.risk.level}>{LEVEL_LABELS[segment.risk.level] ?? segment.risk.level}</Badge>
                    </span>
                  </button>
                ))}
              </div>
              <p className="muted small formula-note">
                score = 0.8 × heuristic + 0.2 × ML prior · {segments.methodology}
              </p>
            </>
          )}
        </Card>

        <Card
          title="Guided demo storylines"
          subtitle="One click injects reproducible synthetic evidence. PREVENT · PROTECT · RESCUE."
        >
          <div className="scenario-list">
            {scenarios.map((scenario) => (
              <div className="scenario-item" key={scenario.id}>
                <div className="scenario-head">
                  <Badge tone={layerTone(scenario.layer)}>{scenario.layer}</Badge>
                  <strong>{scenario.title}</strong>
                </div>
                <p className="muted small">{scenario.description}</p>
                <div className="scenario-foot">
                  <span className="muted small mono">{scenario.id}</span>
                  <Button
                    size="sm"
                    variant={scenario.layer === 'RESCUE' ? 'warn' : 'secondary'}
                    icon="play"
                    loading={running === scenario.id}
                    disabled={running !== null && running !== scenario.id}
                    onClick={() => void runScenario(scenario.id)}
                  >
                    Run scenario
                  </Button>
                </div>
              </div>
            ))}
          </div>

          {runResult && (
            <div className="run-result" role="status">
              <div className="run-result-head">
                <span className="empty-icon success">
                  <Icon name="check" size={16} />
                </span>
                <div>
                  <strong>{runResult.title}</strong>
                  <p className="small">{runResult.summary}</p>
                </div>
              </div>
              <ol className="run-steps">
                {runResult.steps.map((step, index) => (
                  <li key={index}>{step}</li>
                ))}
              </ol>
              <div className="row gap wrap">
                <Link to="/map" className="btn btn-secondary btn-sm">
                  See it on the map
                </Link>
                <Link to="/emergency" className="btn btn-secondary btn-sm">
                  Open incident desk
                </Link>
              </div>
            </div>
          )}
        </Card>
      </div>

      <div className="grid-2">
        <Card
          title="Your active incidents"
          subtitle="Only incidents you created or reported are listed here."
          actions={
            <Link to="/emergency" className="btn btn-ghost btn-sm">
              <span>Emergency desk</span>
              <Icon name="chevronRight" size={14} />
            </Link>
          }
        >
          {myActive.length === 0 ? (
            <EmptyState
              icon="shield"
              title="No open incident workflows"
              hint="If you ever need help, open the Emergency desk to create an incident, review any sensor-triggered incident and call 112."
              action={
                <Link to="/emergency" className="btn btn-secondary btn-sm">
                  Open emergency desk
                </Link>
              }
            />
          ) : (
            <div className="stack">
              {myActive.map((incident) => (
                <div className="incident-row" key={incident.public_id}>
                  <div className="incident-row-top">
                    <div className="row gap wrap">
                      <Badge tone={incident.priority === 'P1' ? 'danger' : incident.priority === 'P2' ? 'high' : 'warn'}>{PRIORITY_LABELS[incident.priority] ?? incident.priority}</Badge>
                      <Badge tone={incident.status === 'escalated_simulated' ? 'danger' : 'warn'} dot>
                        {INCIDENT_STATUS_LABELS[incident.status] ?? incident.status}
                      </Badge>
                    </div>
                    <span className="muted small">{timeAgo(incident.created_at)}</span>
                  </div>
                  <p className="incident-desc">{incident.description}</p>
                  <div className="incident-row-foot">
                    <span className="muted small">
                      <Icon name="pin" size={13} /> {incident.location_text}
                    </span>
                    <Link to={`/emergency?focus=${incident.public_id}`} className="btn btn-secondary btn-sm">
                      Open workflow
                    </Link>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        <Card
          title="Recent notifications"
          subtitle="Simulated contact messages and responder updates appear here."
          actions={
            <Link to="/history" className="btn btn-ghost btn-sm">
              <span>History</span>
              <Icon name="chevronRight" size={14} />
            </Link>
          }
        >
          {notifications && notifications.items.length === 0 ? (
            <EmptyState icon="bell" title="No notifications yet" hint="Create a simulated dispatch or run a demo scenario to see how notifications look." />
          ) : (
            <div className="notif-inline-list">
              {notifications?.items.slice(0, 5).map((item) => (
                <div className={`notif-inline ${item.read_at ? '' : 'unread'}`} key={item.id}>
                  <span className={`notif-dot sev-${item.severity}`} aria-hidden="true" />
                  <div>
                    <div className="notif-inline-title">
                      {item.title} {!item.read_at && <span className="unread-tag">new</span>}
                    </div>
                    <p className="muted small">{item.message}</p>
                    <span className="muted small">{timeAgo(item.created_at)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>
    </div>
  )
}
