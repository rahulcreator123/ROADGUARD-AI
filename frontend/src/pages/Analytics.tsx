import type { CSSProperties } from 'react'
import { useCallback, useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useToast } from '../context/ToastContext'
import { api, apiDownload, buildQuery, errorMessage, type HotspotOut } from '../lib/client'
import {
  CLASSIFICATION_LABELS,
  fmtDateTime,
  HAZARD_TYPE_LABELS,
  INCIDENT_STATUS_LABELS,
  LEVEL_LABELS,
  PATTERN_LABELS,
  PRIORITY_LABELS,
  round1,
  scoreLevel,
} from '../lib/format'
import { Icon } from '../components/Icons'
import { Badge, Button, Card, EmptyState, ErrorBlock, LoadingBlock, Meter, PageHeader, Sparkline, StatCard } from '../components/ui'

interface Overview {
  generated_at: string
  risk: {
    summary: Record<string, any>
    top_segments: { segment_id: number; code: string | null; name: string | null; score: number; level: string; trend: string }[]
    disclaimer: string
  }
  reports: {
    window_days: number
    hazards: { total: number; in_window: number; by_type: Record<string, number>; by_severity: Record<string, number>; by_status: Record<string, number> }
    near_misses: { total: number; in_window: number; by_context: Record<string, number>; by_pattern: Record<string, number>; by_severity: Record<string, number>; by_status: Record<string, number> }
    daily: { date: string; hazards: number; near_misses: number }[]
  }
  incidents: {
    total: number
    last_30d: number
    by_status: Record<string, number>
    by_priority: Record<string, number>
    by_trigger: Record<string, number>
    daily_14d: { date: string; count: number }[]
  }
  sensors: {
    sessions_total: number
    sessions_active: number
    events_last_30d: number
    anomalies_last_30d: number
    by_classification_last_30d: Record<string, number>
    daily_14d: { date: string; count: number }[]
  }
  hotspots: { count: number; top: HotspotOut[]; disclaimer: string }
}

interface ReportAnalytics {
  moderation: { hazards_verified: number; near_misses_verified: number; hazards_moderated: number; near_misses_moderated: number }
  data_source: string
}

function BarChart({ data, color = 'var(--info)' }: { data: { label: string; value: number }[]; color?: string }) {
  const max = Math.max(1, ...data.map((entry) => entry.value))
  return (
    <div className="bar-chart" style={{ '--bar-color': color } as CSSProperties} role="img" aria-label="Bar chart">
      {data.map((entry, index) => (
        <div className="bar-col" key={`${entry.label}-${index}`} title={`${entry.label}: ${entry.value}`}>
          <div className="bar-track">
            <div className="bar-fill" style={{ height: `${(entry.value / max) * 100}%` }} />
          </div>
          <span className="bar-label">{entry.label}</span>
        </div>
      ))}
    </div>
  )
}

function HBarList({ data, color = 'var(--info)', valueLabel }: { data: [string, number][]; color?: string; valueLabel?: (key: string, value: number) => string }) {
  const max = Math.max(1, ...data.map(([, value]) => value))
  if (!data.length) return <p className="muted small">No data yet.</p>
  return (
    <div className="hbar-list">
      {data.map(([key, value]) => (
        <div className="hbar-row" key={key}>
          <span className="hbar-label">{key}</span>
          <div className="meter">
            <div className="meter-fill" style={{ width: `${(value / max) * 100}%`, background: color }} />
          </div>
          <span className="hbar-value mono">{valueLabel ? valueLabel(key, value) : value}</span>
        </div>
      ))}
    </div>
  )
}

export function AnalyticsPage() {
  const { notify } = useToast()
  const [overview, setOverview] = useState<Overview | null>(null)
  const [reports, setReports] = useState<ReportAnalytics | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [dataset, setDataset] = useState('summary')
  const [format, setFormat] = useState('json')
  const [downloading, setDownloading] = useState(false)

  const load = useCallback(async () => {
    setLoading(true)
    setError(null)
    try {
      const [ov, rep] = await Promise.all([
        api.get<Overview>('/api/analytics/overview'),
        api.get<ReportAnalytics>('/api/analytics/reports?days=30'),
      ])
      setOverview(ov)
      setReports(rep)
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    void load()
  }, [load])

  const download = async () => {
    setDownloading(true)
    try {
      await apiDownload(`/api/analytics/export${buildQuery({ dataset, format })}`, `roadguard-${dataset}.${format}`)
      notify(`${dataset.replace('_', ' ')} export downloaded as ${format.toUpperCase()}.`, 'success')
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setDownloading(false)
    }
  }

  if (loading && !overview) return <LoadingBlock label="Crunching the demo analytics…" />
  if (error && !overview) return <ErrorBlock message={error} onRetry={() => void load()} />
  if (!overview) return null

  const avgScore = Number(overview.risk.summary?.average_score ?? 0)
  const avgLevel = scoreLevel(avgScore)
  const dailyHazards = overview.reports.daily
  const dailyChart = dailyHazards.map((entry, index) => ({
    label: index % 5 === 0 || index === dailyHazards.length - 1 ? entry.date.slice(8) : '',
    value: entry.hazards,
  }))
  const dailyNearChart = dailyHazards.map((entry, index) => ({
    label: index % 5 === 0 || index === dailyHazards.length - 1 ? entry.date.slice(8) : '',
    value: entry.near_misses,
  }))
  const incidentChart = overview.incidents.daily_14d.map((entry, index) => ({
    label: index % 2 === 0 || index === overview.incidents.daily_14d.length - 1 ? entry.date.slice(8) : '',
    value: entry.count,
  }))
  const sensorChart = overview.sensors.daily_14d.map((entry, index) => ({
    label: index % 2 === 0 || index === overview.sensors.daily_14d.length - 1 ? entry.date.slice(8) : '',
    value: entry.count,
  }))
  const sensorClasses: [string, number][] = Object.entries(overview.sensors.by_classification_last_30d).sort((a, b) => b[1] - a[1])
  const hazardTypes: [string, number][] = Object.entries(overview.reports.hazards.by_type).sort((a, b) => b[1] - a[1])
  const patterns: [string, number][] = Object.entries(overview.reports.near_misses.by_pattern).sort((a, b) => b[1] - a[1])
  const incidentStatuses: [string, number][] = Object.entries(overview.incidents.by_status)
  const priorities: [string, number][] = Object.entries(overview.incidents.by_priority)
  const triggers: [string, number][] = Object.entries(overview.incidents.by_trigger)
  const nearMissLine = dailyHazards.map((entry) => entry.near_misses)

  return (
    <div className="page">
      <PageHeader
        eyebrow="Insights · admin only"
        title="Analytics & exports"
        subtitle="An aggregated view of risk, reports, incidents and sensor activity across the demo workspace. Generated from synthetic data."
        actions={
          <Button variant="secondary" icon="refresh" loading={loading} onClick={() => void load()}>
            Refresh
          </Button>
        }
      />

      <div className="callout callout-neutral">
        <Icon name="info" size={18} />
        <div>
          <strong>Synthetic demonstration data.</strong> Figures on this page reflect seeded and scenario-generated demo activity only. {overview.risk.disclaimer}
        </div>
      </div>

      <div className="stat-grid stat-grid-4">
        <StatCard label="Network average risk" value={round1(avgScore)} hint={`${LEVEL_LABELS[avgLevel] ?? avgLevel} · ${overview.risk.top_segments.length} top segments shown`} icon="target" tone={avgLevel} />
        <StatCard label="Total hazards" value={overview.reports.hazards.total} hint={`${overview.reports.hazards.in_window} in the last ${overview.reports.window_days} days`} icon="alert" />
        <StatCard label="Total near-misses" value={overview.reports.near_misses.total} hint={`${overview.reports.near_misses.in_window} in the last ${overview.reports.window_days} days`} icon="near" />
        <StatCard label="Incidents" value={overview.incidents.total} hint={`${overview.incidents.last_30d} in last 30 days · ${overview.incidents.by_status.escalated_simulated ?? 0} simulated-dispatch`} icon="phone" tone={(overview.incidents.by_status.escalated_simulated ?? 0) > 0 ? 'warn' : 'neutral'} />
        <StatCard label="Sensor windows (30 d)" value={overview.sensors.events_last_30d} hint={`${overview.sensors.anomalies_last_30d} anomaly-flagged`} icon="pulse" />
        <StatCard label="Monitoring sessions" value={overview.sensors.sessions_total} hint={`${overview.sensors.sessions_active} currently active`} icon="pulse" />
        <StatCard label="Report hotspots" value={overview.hotspots.count} hint="45-day DBSCAN-style clusters (0.25 km)" icon="map" />
        <StatCard label="Reports verified" value={(reports?.moderation.hazards_verified ?? 0) + (reports?.moderation.near_misses_verified ?? 0)} hint={`${reports?.moderation.hazards_moderated ?? 0} hazards and ${reports?.moderation.near_misses_moderated ?? 0} near-misses moderated`} icon="check" />
      </div>

      <div className="grid-2">
        <Card title="Community reports over time" subtitle={`Daily new hazard reports in the last ${overview.reports.window_days} days.`}>
          <BarChart data={dailyChart} color="var(--info)" />
          <div className="chart-foot">
            <span className="muted small">Peak day: {Math.max(0, ...dailyHazards.map((d) => d.hazards))} hazards</span>
            <span className="muted small">Total in window: {overview.reports.hazards.in_window}</span>
          </div>
        </Card>
        <Card title="Near-misses over time" subtitle="Hover a bar for the exact daily count.">
          <BarChart data={dailyNearChart} color="var(--warn)" />
          <div className="chart-foot">
            <div className="row gap">
              <Sparkline points={nearMissLine} width={140} height={34} color="var(--warn)" />
              <span className="muted small">Trend across the window</span>
            </div>
            <span className="muted small">Total in window: {overview.reports.near_misses.in_window}</span>
          </div>
        </Card>
      </div>

      <div className="grid-2">
        <Card title="Hazard mix" subtitle="Active (non-rejected) hazards by type.">
          <HBarList data={hazardTypes.map(([key, value]) => [HAZARD_TYPE_LABELS[key] ?? key, value])} />
        </Card>
        <Card title="Near-miss conflict patterns" subtitle="Classifier-assigned patterns on active reports.">
          {patterns.length === 0 ? (
            <EmptyState icon="near" title="No patterns yet" hint="Seed data should contain near-misses; run the guided demo scenarios to add more." />
          ) : (
            <HBarList data={patterns.map(([key, value]) => [PATTERN_LABELS[key] ?? key, value])} color="var(--warn)" />
          )}
        </Card>
      </div>

      <div className="grid-2">
        <Card title="Incident pipeline" subtitle="All incidents by current status and priority.">
          <div className="grid-2 compact-grid">
            <div>
              <h3 className="mini-head">By status</h3>
              <HBarList data={incidentStatuses.map(([key, value]) => [INCIDENT_STATUS_LABELS[key] ?? key, value])} color="var(--danger)" />
            </div>
            <div>
              <h3 className="mini-head">By priority</h3>
              <HBarList data={priorities.map(([key, value]) => [PRIORITY_LABELS[key] ?? key, value])} color="var(--high)" />
              <h3 className="mini-head">By trigger</h3>
              <div className="chips">
                {triggers.map(([key, value]) => (
                  <span className="chip" key={key}>
                    {key.replace(/_/g, ' ')} × {value}
                  </span>
                ))}
              </div>
            </div>
          </div>
          <h3 className="mini-head">New incidents · last 14 days</h3>
          <BarChart data={incidentChart} color="var(--danger)" />
        </Card>
        <Card title="Sensor pipeline" subtitle="Windows evaluated in the last 30 days.">
          <h3 className="mini-head">By classification</h3>
          <HBarList
            data={sensorClasses.map(([key, value]) => [CLASSIFICATION_LABELS[key] ?? key, value])}
            color="var(--info)"
          />
          <h3 className="mini-head">Windows per day · last 14 days</h3>
          <BarChart data={sensorChart} color="var(--info)" />
        </Card>
      </div>

      <div className="grid-2">
        <Card title="Highest-risk segments" subtitle="Composite risk index from the latest recompute. Not a validated crash probability.">
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Segment</th>
                  <th>Score</th>
                  <th>Level</th>
                  <th>Trend</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {overview.risk.top_segments.map((segment) => (
                  <tr key={segment.segment_id}>
                    <td>
                      <strong>{segment.name ?? '—'}</strong> <span className="muted mono small">{segment.code}</span>
                    </td>
                    <td>
                      <strong>{segment.score.toFixed(1)}</strong>
                      <Meter value={segment.score} tone={segment.level} />
                    </td>
                    <td><Badge tone={segment.level}>{LEVEL_LABELS[segment.level] ?? segment.level}</Badge></td>
                    <td><Badge tone={segment.trend === 'rising' ? 'high' : segment.trend === 'falling' ? 'success' : 'neutral'}>{segment.trend}</Badge></td>
                    <td>
                      <Link to={`/map?segment=${segment.code ?? ''}`} className="btn btn-ghost btn-sm">Map</Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="muted small">{overview.risk.disclaimer}</p>
        </Card>

        <Card title="Top report hotspots" subtitle={overview.hotspots.disclaimer}>
          {overview.hotspots.top.length === 0 ? (
            <EmptyState icon="target" title="No hotspots found" hint="Hotspots appear when nearby reports cluster together." />
          ) : (
            <div className="rank-list">
              {overview.hotspots.top.map((spot, index) => (
                <div className="rank-item static" key={spot.cluster_id}>
                  <span className="rank-num">{index + 1}</span>
                  <span className="rank-main">
                    <span className="rank-name">{spot.label}</span>
                    <Meter value={spot.risk_score} tone={spot.level} />
                    <span className="muted small">
                      {spot.report_count} reports · {spot.hazard_count} hazards · {spot.near_miss_count} near-misses · radius {spot.radius_m.toFixed(0)} m
                    </span>
                  </span>
                  <span className="rank-score">
                    <strong>{spot.risk_score.toFixed(1)}</strong>
                    <Badge tone={spot.level}>{LEVEL_LABELS[spot.level] ?? spot.level}</Badge>
                  </span>
                </div>
              ))}
            </div>
          )}
        </Card>
      </div>

      <Card title="Export data" subtitle="Admin exports are generated server-side from the current demo workspace. CSV files open in Excel; JSON includes metadata.">
        <div className="export-row">
          <label className="field">
            <span>Dataset</span>
            <select className="select" value={dataset} onChange={(e) => setDataset(e.target.value)}>
              <option value="summary">Summary — daily report counts (30 days)</option>
              <option value="hazards">Hazard reports</option>
              <option value="near_misses">Near-miss reports</option>
              <option value="incidents">Incidents</option>
              <option value="risk">Risk scores by segment</option>
            </select>
          </label>
          <label className="field">
            <span>Format</span>
            <select className="select" value={format} onChange={(e) => setFormat(e.target.value)}>
              <option value="json">JSON</option>
              <option value="csv">CSV</option>
            </select>
          </label>
          <Button variant="primary" icon="download" loading={downloading} onClick={() => void download()}>
            Download export
          </Button>
        </div>
        <p className="muted small">
          Export includes personal identifiers only where present in the underlying dataset. Download timestamp is recorded in the audit log. Overview generated {fmtDateTime(overview.generated_at)}.
        </p>
      </Card>
    </div>
  )
}
