import { useCallback, useEffect, useMemo, useState } from 'react'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../context/ToastContext'
import { api, errorMessage, type AuditListOut, type AuditLogOut, type UserOut } from '../lib/client'
import { fmtDateTime, timeAgo } from '../lib/format'
import { Icon } from '../components/Icons'
import { Badge, Button, Card, EmptyState, ErrorBlock, LoadingBlock, Modal, PageHeader, StatCard, Tabs } from '../components/ui'

interface RegistryModel {
  name?: string
  version?: string
  algorithm?: string
  purpose?: string
  metrics?: Record<string, unknown>
  notes?: string
}

interface MlResponse {
  artifacts_present: boolean | Record<string, boolean>
  registry: {
    generated_at?: string
    models?: Record<string, RegistryModel>
    dataset?: { trained_at?: string; training_seconds?: number; disclaimer?: string; type?: string }
    disclaimer?: string
  }
  notice: string
  methodology_doc: string
}

interface SystemResponse {
  app: string
  version: string
  tagline: string
  checked_at: string
  database: { dialect: string }
  demo_mode: boolean
  simulation_notice: string
  models: { available: boolean | Record<string, boolean>; trained_at?: string | null }
  counts: Record<string, number>
}

const MODEL_TITLES: Record<string, string> = {
  risk: 'Road Risk Prior',
  near_miss: 'Near-Miss Pattern Classifier',
  suspicion: 'Sensor-Fusion Suspicion',
  motion_anomaly: 'Motion Anomaly Detector',
}

const METRIC_LABELS: Record<string, string> = {
  accuracy: 'Accuracy',
  precision: 'Precision',
  recall: 'Recall',
  f1: 'F1 score',
  roc_auc: 'ROC-AUC',
  log_loss: 'Log loss',
  brier_score: 'Brier score',
  macro_f1: 'Macro F1',
  weighted_f1: 'Weighted F1',
  threshold: 'Threshold (0–100)',
  normal_false_positive_rate: 'Normal false-positive rate',
  overall_recall: 'Overall recall',
  positive_rate_test: 'Positive rate (test)',
  positive_rate_test_set: 'Positive rate (test)',
  test_samples: 'Test samples',
  train_samples: 'Train samples',
  eval_normal_windows: 'Eval normal windows',
  eval_anomaly_windows: 'Eval anomaly windows',
  train_normal_windows: 'Train normal windows',
  mean_anomaly_score_normal: 'Mean score (normal)',
}

const COUNT_LABELS: Record<string, string> = {
  users: 'Users',
  active_users: 'Active users',
  admins: 'Active admins',
  segments: 'Road segments',
  risk_scores: 'Risk scores',
  hazards: 'Hazard reports',
  near_misses: 'Near-miss reports',
  incidents: 'Incidents',
  incident_assignments: 'Unit assignments',
  responders: 'Simulated responders',
  sessions: 'Monitoring sessions',
  active_sessions: 'Active sessions',
  sensor_events: 'Sensor windows',
  notifications: 'Notifications',
  audit_logs: 'Audit entries',
}

function formatMetric(key: string, value: number): string {
  if (['test_samples', 'train_samples', 'eval_normal_windows', 'eval_anomaly_windows', 'train_normal_windows'].includes(key)) return String(Math.round(value))
  if (key === 'threshold') return value.toFixed(0)
  if (Math.abs(value) <= 1) return `${(value * 100).toFixed(1)}%`
  return value.toFixed(2)
}

function MetricGrid({ metrics }: { metrics?: Record<string, unknown> }) {
  const entries = Object.entries(metrics ?? {}).filter(([, value]) => typeof value === 'number') as [string, number][]
  if (!entries.length) return <p className="muted small">No numeric metrics recorded.</p>
  return (
    <div className="metric-grid">
      {entries.map(([key, value]) => (
        <div className="metric" key={key}>
          <span className="metric-label">{METRIC_LABELS[key] ?? key.replace(/_/g, ' ')}</span>
          <span className="metric-value mono">{formatMetric(key, value)}</span>
        </div>
      ))}
    </div>
  )
}

export function AdminPage() {
  const { user: me } = useAuth()
  const { notify } = useToast()
  const [tab, setTab] = useState('users')
  const [users, setUsers] = useState<UserOut[] | null>(null)
  const [audit, setAudit] = useState<AuditLogOut[] | null>(null)
  const [auditTotal, setAuditTotal] = useState(0)
  const [ml, setMl] = useState<MlResponse | null>(null)
  const [system, setSystem] = useState<SystemResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [userSearch, setUserSearch] = useState('')
  const [auditSearch, setAuditSearch] = useState('')
  const [savingUser, setSavingUser] = useState<number | null>(null)
  const [retrainOpen, setRetrainOpen] = useState(false)
  const [retraining, setRetraining] = useState(false)
  const [resetOpen, setResetOpen] = useState(false)
  const [resetting, setResetting] = useState(false)
  const [resetResult, setResetResult] = useState<{ detail: string; counts?: Record<string, number> } | null>(null)

  const load = useCallback(async (silent = false) => {
    if (silent) setRefreshing(true)
    else setLoading(true)
    setError(null)
    try {
      const [userData, auditData, mlData, systemData] = await Promise.all([
        api.get<{ items: UserOut[]; total: number }>('/api/admin/users?limit=200'),
        api.get<AuditListOut>('/api/admin/audit?limit=100'),
        api.get<MlResponse>('/api/admin/ml'),
        api.get<SystemResponse>('/api/admin/system'),
      ])
      setUsers(userData.items)
      setAudit(auditData.items)
      setAuditTotal(auditData.total)
      setMl(mlData)
      setSystem(systemData)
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

  const filteredUsers = useMemo(() => {
    const query = userSearch.trim().toLowerCase()
    if (!query) return users ?? []
    return (users ?? []).filter((entry) => entry.name.toLowerCase().includes(query) || entry.email.toLowerCase().includes(query) || entry.role.includes(query))
  }, [users, userSearch])

  const filteredAudit = useMemo(() => {
    const query = auditSearch.trim().toLowerCase()
    if (!query) return audit ?? []
    return (audit ?? []).filter((entry) => entry.actor.toLowerCase().includes(query) || entry.action.toLowerCase().includes(query) || entry.detail.toLowerCase().includes(query) || entry.entity_id.toLowerCase().includes(query))
  }, [audit, auditSearch])

  const updateUser = async (target: UserOut, patch: { role?: 'user' | 'admin'; is_active?: boolean }) => {
    setSavingUser(target.id)
    try {
      const updated = await api.patch<UserOut>(`/api/admin/users/${target.id}`, patch)
      setUsers((current) => (current ?? []).map((entry) => (entry.id === updated.id ? updated : entry)))
      notify(`${updated.name}: ${updated.role}${updated.is_active ? '' : ' (deactivated)'}.`, 'success')
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setSavingUser(null)
    }
  }

  const retrain = async () => {
    setRetraining(true)
    try {
      const result = await api.post<{ retrain: { seconds: number }; recomputed_segments: number; notice: string }>('/api/admin/ml/retrain')
      notify(`Models retrained in ${result.retrain.seconds}s; ${result.recomputed_segments} segments recomputed.`, 'success')
      setRetrainOpen(false)
      await load(true)
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setRetraining(false)
    }
  }

  const resetDemo = async () => {
    setResetting(true)
    try {
      const result = await api.post<{ detail: string; ok: boolean; meta?: { counts?: Record<string, number> } | null }>('/api/demo/reset')
      setResetResult({ detail: result.detail, counts: result.meta?.counts })
      notify('Demo workspace reset and reseeded.', 'success')
      setResetOpen(false)
      await load(true)
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setResetting(false)
    }
  }

  if (loading && !system) return <LoadingBlock label="Loading admin workspace…" />
  if (error && !system) return <ErrorBlock message={error} onRetry={() => void load()} />

  const counts = system?.counts ?? {}
  const registryModels = ml?.registry.models ?? {}
  const modelOrder = ['risk', 'near_miss', 'suspicion', 'motion_anomaly'].filter((key) => registryModels[key])
  const extraModels = Object.keys(registryModels).filter((key) => !modelOrder.includes(key))

  const tabs = [
    { id: 'users', label: 'Users', count: users?.length },
    { id: 'ml', label: 'ML registry', count: Object.keys(registryModels).length },
    { id: 'audit', label: 'Audit log', count: auditTotal },
    { id: 'system', label: 'System & demo', count: counts.sensor_events },
  ]

  return (
    <div className="page">
      <PageHeader
        eyebrow="Admin only"
        title="Admin & ML operations"
        subtitle="Manage accounts, inspect model governance, review the audit trail and reset the synthetic demo workspace."
        actions={
          <Button variant="secondary" icon="refresh" loading={refreshing} onClick={() => void load(true)}>
            Refresh
          </Button>
        }
      />

      <div className="stat-grid stat-grid-6">
        <StatCard label="Users" value={counts.users ?? '—'} hint={`${counts.active_users ?? 0} active · ${counts.admins ?? 0} admin${counts.admins === 1 ? '' : 's'}`} icon="user" />
        <StatCard label="Hazard reports" value={counts.hazards ?? '—'} icon="alert" />
        <StatCard label="Near-misses" value={counts.near_misses ?? '—'} icon="near" />
        <StatCard label="Incidents" value={counts.incidents ?? '—'} hint={`${counts.incident_assignments ?? 0} unit assignments`} icon="phone" />
        <StatCard label="Sensor windows" value={counts.sensor_events ?? '—'} hint={`${counts.sessions ?? 0} sessions · ${counts.active_sessions ?? 0} active`} icon="pulse" />
        <StatCard label="Audit entries" value={counts.audit_logs ?? '—'} icon="history" />
      </div>

      {resetResult && (
        <div className="callout callout-success">
          <Icon name="check" size={18} />
          <div>
            <strong>Workspace reset complete.</strong>
            <p>{resetResult.detail}</p>
            {resetResult.counts && (
              <div className="chips">
                {Object.entries(resetResult.counts).map(([key, value]) => (
                  <span className="chip" key={key}>
                    {key.replace(/_/g, ' ')}: {String(value)}
                  </span>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      <Tabs tabs={tabs} active={tab} onChange={setTab} />

      {tab === 'users' && (
        <Card
          title="User management"
          subtitle="Change roles or deactivate accounts. You cannot demote or deactivate yourself, and the last active admin is protected server-side."
          actions={
            <input
              className="input input-sm search-input"
              type="search"
              placeholder="Search name, email or role…"
              value={userSearch}
              onChange={(e) => setUserSearch(e.target.value)}
              aria-label="Search users"
            />
          }
        >
          {filteredUsers.length === 0 ? (
            <EmptyState icon="user" title="No users match" hint="Try a different search." />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Role</th>
                    <th>Status</th>
                    <th>Joined</th>
                    <th>Last login</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredUsers.map((entry) => {
                    const isSelf = entry.id === me?.id
                    const busy = savingUser === entry.id
                    return (
                      <tr key={entry.id}>
                        <td>
                          <strong>{entry.name}</strong> {isSelf && <Badge tone="info">you</Badge>}
                          <div className="muted small">{entry.email}</div>
                        </td>
                        <td>
                          <select
                            className="select select-sm"
                            value={entry.role === 'admin' ? 'admin' : 'user'}
                            disabled={isSelf || busy}
                            aria-label={`Role for ${entry.name}`}
                            onChange={(e) => void updateUser(entry, { role: e.target.value as 'user' | 'admin' })}
                          >
                            <option value="user">user</option>
                            <option value="admin">admin</option>
                          </select>
                        </td>
                        <td>
                          <Badge tone={entry.is_active ? 'success' : 'danger'} dot>
                            {entry.is_active ? 'active' : 'deactivated'}
                          </Badge>
                        </td>
                        <td className="small">{fmtDateTime(entry.created_at)}</td>
                        <td className="small">{entry.last_login_at ? timeAgo(entry.last_login_at) : 'never'}</td>
                        <td>
                          <Button
                            size="sm"
                            variant={entry.is_active ? 'ghost' : 'secondary'}
                            loading={busy}
                            disabled={isSelf}
                            onClick={() => void updateUser(entry, { is_active: !entry.is_active })}
                          >
                            {entry.is_active ? 'Deactivate' : 'Reactivate'}
                          </Button>
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {tab === 'ml' && (
        <div className="stack">
          <Card
            title="ML registry & governance"
            subtitle={`Registry generated ${fmtDateTime(ml?.registry.generated_at ?? system?.models.trained_at)} · training took ${ml?.registry.dataset?.training_seconds ?? '—'} s · trained ${fmtDateTime(ml?.registry.dataset?.trained_at)}`}
            actions={
              <Button variant="warn" icon="refresh" onClick={() => setRetrainOpen(true)}>
                Retrain models
              </Button>
            }
          >
            <div className="callout callout-warn">
              <Icon name="alert" size={18} />
              <div>
                <strong>Synthetic evaluation only.</strong> {ml?.notice} {ml?.registry.dataset?.disclaimer}
              </div>
            </div>
            <p className="muted small">
              Methodology document reference: <span className="mono">{ml?.methodology_doc}</span>. Artifacts present:{' '}
              <span className="mono">{typeof ml?.artifacts_present === 'boolean' ? String(ml.artifacts_present) : JSON.stringify(ml?.artifacts_present)}</span>.
              Retraining rebuilds every model and recomputes all segment risk scores; it takes roughly 10–20 seconds.
            </p>
          </Card>

          <div className="grid-2">
            {[...modelOrder, ...extraModels].map((key) => {
              const model = registryModels[key]
              return (
                <Card
                  key={key}
                  title={MODEL_TITLES[key] ?? model.name ?? key}
                  subtitle={model.version ? `${model.version}${model.algorithm ? ` · ${model.algorithm}` : ''}` : model.algorithm}
                >
                  {model.purpose && <p className="small">{model.purpose}</p>}
                  <MetricGrid metrics={model.metrics} />
                  {model.notes && <p className="muted small">{model.notes}</p>}
                </Card>
              )
            })}
          </div>
        </div>
      )}

      {tab === 'audit' && (
        <Card
          title="Audit log"
          subtitle={`Latest ${audit?.length ?? 0} of ${auditTotal} entries. Search filters the loaded rows on actor, action, entity or detail.`}
          actions={
            <input
              className="input input-sm search-input"
              type="search"
              placeholder="Search audit entries…"
              value={auditSearch}
              onChange={(e) => setAuditSearch(e.target.value)}
              aria-label="Search audit entries"
            />
          }
        >
          {filteredAudit.length === 0 ? (
            <EmptyState icon="history" title="No audit entries match" hint="Try a different search, or reset the demo workspace to generate new activity." />
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>When</th>
                    <th>Actor</th>
                    <th>Action</th>
                    <th>Entity</th>
                    <th>Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {filteredAudit.map((entry) => (
                    <tr key={entry.id}>
                      <td className="small" title={fmtDateTime(entry.created_at)}>{timeAgo(entry.created_at)}</td>
                      <td className="small">{entry.actor}</td>
                      <td><Badge tone="neutral">{entry.action}</Badge></td>
                      <td className="small mono">{entry.entity_type}:{entry.entity_id}</td>
                      <td className="small">{entry.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      )}

      {tab === 'system' && (
        <div className="stack">
          <div className="grid-2">
            <Card title="System status" subtitle={`Checked ${fmtDateTime(system?.checked_at)}`}>
              <div className="kv-list">
                <div><span className="muted">Application</span><strong>{system?.app} v{system?.version}</strong></div>
                <div><span className="muted">Tagline</span><strong>{system?.tagline}</strong></div>
                <div><span className="muted">Database dialect</span><strong className="mono">{system?.database.dialect}</strong></div>
                <div><span className="muted">Demo mode</span><Badge tone={system?.demo_mode ? 'warn' : 'success'}>{system?.demo_mode ? 'enabled' : 'disabled'}</Badge></div>
                <div><span className="muted">Model artifacts</span><Badge tone={system?.models.available ? 'success' : 'danger'}>{system?.models.available ? 'available' : 'missing'}</Badge></div>
                <div><span className="muted">Models trained</span><strong>{system?.models.trained_at ? fmtDateTime(system.models.trained_at) : '—'}</strong></div>
                <div><span className="muted">Methodology reference</span><span className="mono small">docs/AI_METHODOLOGY.md</span></div>
              </div>
              <div className="callout callout-neutral compact">
                <Icon name="shield" size={16} />
                <div>{system?.simulation_notice}</div>
              </div>
            </Card>

            <Card title="Workspace row counts" subtitle="Live database counts across all users.">
              <div className="count-grid">
                {Object.entries(counts).map(([key, value]) => (
                  <div className="count-cell" key={key}>
                    <span className="muted small">{COUNT_LABELS[key] ?? key.replace(/_/g, ' ')}</span>
                    <strong>{value}</strong>
                  </div>
                ))}
              </div>
            </Card>
          </div>

          <Card title="Danger zone: reset demo workspace" subtitle="Irreversible inside this demo. All accounts, reports, incidents, sessions, notifications and audit history are replaced with fresh seed data.">
            <div className="danger-zone">
              <div>
                <strong>Reset and reseed everything</strong>
                <p className="muted small">
                  Use this between judging sessions to return to the pristine baseline: 4 demo accounts, 12 road segments, 44 hazards,
                  16 near-misses, 3 seeded incidents, 7 simulated responders, 17 notifications and 14 sensor windows. You must be an active admin. Existing browsers may need to sign in again if their session looks stale.
                </p>
              </div>
              <Button variant="danger" icon="trash" onClick={() => setResetOpen(true)}>
                Reset demo workspace
              </Button>
            </div>
          </Card>
        </div>
      )}

      <Modal
        open={retrainOpen}
        title="Retrain all models?"
        onClose={() => (retraining ? undefined : setRetrainOpen(false))}
        footer={
          <>
            <Button variant="ghost" disabled={retraining} onClick={() => setRetrainOpen(false)}>
              Cancel
            </Button>
            <Button variant="warn" icon="refresh" loading={retraining} onClick={() => void retrain()}>
              Retrain & recompute
            </Button>
          </>
        }
      >
        <p>
          Retraining rebuilds all four synthetic-data models and recomputes risk scores for every road segment. This usually takes 10–20 seconds,
          and it writes an audit entry. Metrics will remain synthetic hold-out estimates, not real-world validation.
        </p>
      </Modal>

      <Modal
        open={resetOpen}
        title="Reset the demo workspace?"
        onClose={() => (resetting ? undefined : setResetOpen(false))}
        footer={
          <>
            <Button variant="ghost" disabled={resetting} onClick={() => setResetOpen(false)}>
              Cancel
            </Button>
            <Button variant="danger" icon="trash" loading={resetting} onClick={() => void resetDemo()}>
              Yes, reset everything
            </Button>
          </>
        }
      >
        <p>
          This deletes all current demo data — including accounts you created, reports, incidents, sensor sessions and audit history — and reseeds the
          original synthetic baseline. It cannot be undone. Any user sessions may need to sign in again.
        </p>
      </Modal>
    </div>
  )
}
