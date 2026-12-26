import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../context/ToastContext'
import { api, apiDownload, errorMessage, type MeOut, type SettingsOut } from '../lib/client'
import { fmtDate } from '../lib/format'
import { Icon } from '../components/Icons'
import { Badge, Button, Card, Field, Modal, PageHeader, StatCard } from '../components/ui'

interface RiderSummary {
  reports: { hazards: number; near_misses: number }
  incidents: { total: number; active: number }
  sensors: { sessions_total: number; events_last_30d: number; anomalies_last_30d: number }
}

const RETENTION_OPTIONS = [30, 90, 180, 365, 730, 1095, 3650]

export function SettingsPage() {
  const { user, settings, refreshMe, setSettings, logout } = useAuth()
  const { notify } = useToast()
  const navigate = useNavigate()
  const [name, setName] = useState(user?.name ?? '')
  const [nameError, setNameError] = useState<string | null>(null)
  const [nameBusy, setNameBusy] = useState(false)
  const [settingsBusy, setSettingsBusy] = useState<string | null>(null)
  const [exportBusy, setExportBusy] = useState(false)
  const [summary, setSummary] = useState<RiderSummary | null>(null)
  const [contactCount, setContactCount] = useState<number | null>(null)
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deletePassword, setDeletePassword] = useState('')
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  useEffect(() => {
    setName(user?.name ?? '')
  }, [user?.name])

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        const [rider, contacts] = await Promise.all([
          api.get<RiderSummary>('/api/analytics/rider'),
          api.get<{ id: number }[]>('/api/users/me/contacts'),
        ])
        if (!active) return
        setSummary(rider)
        setContactCount(contacts.length)
      } catch {
        if (active) {
          setSummary(null)
          setContactCount(null)
        }
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [])

  const saveName = async () => {
    const cleaned = name.trim().replace(/\s+/g, ' ')
    if (cleaned.length < 2) {
      setNameError('Enter at least 2 characters.')
      return
    }
    if (cleaned.length > 80) {
      setNameError('Name must be 80 characters or fewer.')
      return
    }
    setNameError(null)
    if (cleaned === user?.name) {
      notify('No changes to save.', 'info')
      return
    }
    setNameBusy(true)
    try {
      const updated = await api.patch<MeOut>('/api/users/me', { name: cleaned })
      setName(updated.user.name)
      await refreshMe()
      notify('Profile name updated.', 'success')
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setNameBusy(false)
    }
  }

  const updateSetting = async (patch: Partial<SettingsOut>, busyKey: string, message: string) => {
    setSettingsBusy(busyKey)
    try {
      const updated = await api.patch<SettingsOut>('/api/users/me/settings', patch)
      setSettings(updated)
      notify(message, 'success')
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setSettingsBusy(null)
    }
  }

  const exportData = async () => {
    setExportBusy(true)
    try {
      await apiDownload('/api/users/me/export', 'roadguard-my-data.json')
      notify('Your data export was downloaded as JSON.', 'success')
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setExportBusy(false)
    }
  }

  const openDelete = () => {
    setDeletePassword('')
    setDeleteError(null)
    setDeleteOpen(true)
  }

  const deleteAccount = async () => {
    if (!deletePassword) {
      setDeleteError('Enter your password to confirm.')
      return
    }
    setDeleteError(null)
    setDeleteBusy(true)
    try {
      const result = await api.delete<{ detail: string }>('/api/users/me', { password: deletePassword })
      setDeleteOpen(false)
      notify(result.detail, 'success')
      logout()
      navigate('/login', { replace: true })
    } catch (err) {
      setDeleteError(errorMessage(err))
    } finally {
      setDeleteBusy(false)
    }
  }

  if (!user || !settings) return null

  const retention = settings.data_retention_days

  return (
    <div className="page">
      <PageHeader
        eyebrow="Account"
        title="Profile, privacy & data"
        subtitle="Manage how you appear in the demo workspace, what notifications are simulated, and your personal data."
      />

      <div className="stat-grid">
        <StatCard label="Hazard reports" value={summary?.reports.hazards ?? '—'} hint="Submitted by you" icon="alert" />
        <StatCard label="Near-misses" value={summary?.reports.near_misses ?? '—'} hint="Logged by you" icon="near" />
        <StatCard label="Incidents linked" value={summary?.incidents.total ?? '—'} hint={`${summary?.incidents.active ?? 0} active`} icon="phone" />
        <StatCard label="Monitoring sessions" value={summary?.sensors.sessions_total ?? '—'} hint={`${summary?.sensors.anomalies_last_30d ?? 0} anomalies in 30 days`} icon="pulse" />
      </div>

      <div className="grid-2">
        <Card title="Profile" subtitle="Your display name appears on reports, incidents and audit entries.">
          <div className="kv-list">
            <div>
              <span className="muted">Email</span>
              <strong className="mono">{user.email}</strong>
            </div>
            <div>
              <span className="muted">Account role</span>
              <Badge tone={user.role === 'admin' ? 'warn' : 'info'}>{user.role}</Badge>
            </div>
            <div>
              <span className="muted">Member since</span>
              <strong>{fmtDate(user.created_at)}</strong>
            </div>
          </div>
          <Field label="Display name" htmlFor="profile-name" error={nameError ?? undefined} hint="2–80 characters. Saved changes are written to the audit log." required>
            <div className="row gap">
              <input
                id="profile-name"
                className="input"
                value={name}
                maxLength={80}
                autoComplete="name"
                onChange={(e) => setName(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') void saveName()
                }}
              />
              <Button variant="primary" loading={nameBusy} onClick={() => void saveName()}>
                Save
              </Button>
            </div>
          </Field>
        </Card>

        <Card title="Privacy preferences" subtitle="Applied to your account immediately and recorded in the audit log.">
          <div className="stack">
            <div className="switch-row">
              <div>
                <div className="switch-title">Share reports in anonymous community aggregates</div>
                <p className="muted small">
                  Recorded as your preference. Community analytics only ever show aggregate counts and never display your identity to other users.
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={settings.share_reports_anonymously}
                aria-label="Share reports anonymously"
                className={`switch ${settings.share_reports_anonymously ? 'on' : ''}`}
                disabled={settingsBusy !== null}
                onClick={() =>
                  void updateSetting(
                    { share_reports_anonymously: !settings.share_reports_anonymously },
                    'share',
                    settings.share_reports_anonymously ? 'Anonymous aggregate sharing turned off.' : 'Anonymous aggregate sharing turned on.',
                  )
                }
              />
            </div>

            <div className="switch-row">
              <div>
                <div className="switch-title">Notify emergency contacts (simulated)</div>
                <p className="muted small">
                  When an incident you created is escalated in the demo, the timeline records “notified (simulated)” entries for contacts with
                  notifications enabled. No real SMS, call or email is ever sent.
                </p>
              </div>
              <button
                type="button"
                role="switch"
                aria-checked={settings.notify_emergency_contacts}
                aria-label="Notify emergency contacts"
                className={`switch ${settings.notify_emergency_contacts ? 'on' : ''}`}
                disabled={settingsBusy !== null}
                onClick={() =>
                  void updateSetting(
                    { notify_emergency_contacts: !settings.notify_emergency_contacts },
                    'contacts',
                    settings.notify_emergency_contacts
                      ? 'Simulated emergency-contact notifications disabled.'
                      : 'Simulated emergency-contact notifications enabled.',
                  )
                }
              />
            </div>

            <div className="field">
              <label htmlFor="retention-days">Preferred data-retention window</label>
              <select
                id="retention-days"
                className="select"
                value={RETENTION_OPTIONS.includes(retention) ? retention : ''}
                disabled={settingsBusy !== null}
                onChange={(e) => {
                  const days = Number(e.target.value)
                  if (days) void updateSetting({ data_retention_days: days }, 'retention', `Retention preference set to ${days} days.`)
                }}
              >
                {!RETENTION_OPTIONS.includes(retention) && <option value="">{retention} days (current)</option>}
                {RETENTION_OPTIONS.map((days) => (
                  <option key={days} value={days}>
                    {days} days
                  </option>
                ))}
              </select>
              <div className="field-hint">
                Stored as your stated preference on this account. Automated purging is not switched on in the hackathon demo, so nothing is deleted
                by this setting; use “Download my data” or account deletion to control your records directly.
              </div>
            </div>
          </div>
        </Card>
      </div>

      <div className="grid-2">
        <Card
          title="Safety & monitoring"
          subtitle="Consent for sensors, GPS acknowledgements and emergency contacts live together on the Rider Safety page."
          actions={
            <Link to="/rider" className="btn btn-secondary btn-sm">
              <Icon name="rider" size={14} />
              <span>Open Rider Safety</span>
            </Link>
          }
        >
          <div className="kv-list">
            <div>
              <span className="muted">Sensor-monitoring consent</span>
              <Badge tone={settings.sensor_monitoring_consent ? 'success' : 'neutral'} dot>
                {settings.sensor_monitoring_consent ? 'granted' : 'not granted'}
              </Badge>
            </div>
            <div>
              <span className="muted">Location-permission acknowledgement</span>
              <Badge tone={settings.location_permission_ack ? 'success' : 'neutral'} dot>
                {settings.location_permission_ack ? 'acknowledged' : 'not acknowledged'}
              </Badge>
            </div>
            <div>
              <span className="muted">Saved emergency contacts</span>
              <strong>{contactCount ?? '—'} / 10</strong>
            </div>
            <div>
              <span className="muted">Anomalies detected (30 days)</span>
              <strong>{summary?.sensors.anomalies_last_30d ?? '—'}</strong>
            </div>
          </div>
          <p className="muted small">
            Live sensor capture only runs in a session you explicitly start, and only while consent is granted. Withdraw consent at any time on the
            Rider Safety page. In an emergency, always call 112 first.
          </p>
        </Card>

        <Card title="Your data" subtitle="Download a machine-readable copy of everything linked to your account.">
          <p className="small">
            The export includes your profile, settings, emergency contacts, hazard reports, near-miss reports, incidents, monitoring sessions, sensor
            events and notifications. Every export writes an audit entry.
          </p>
          <div className="row gap wrap">
            <Button variant="primary" icon="download" loading={exportBusy} onClick={() => void exportData()}>
              Download my data (JSON)
            </Button>
            <Link to="/history" className="btn btn-ghost btn-md">
              <Icon name="history" size={16} />
              <span>View my history</span>
            </Link>
          </div>
          <div className="callout callout-neutral compact">
            <Icon name="info" size={16} />
            <div>This workspace contains synthetic demo data. Exports are for transparency and hackathon demonstration only.</div>
          </div>
        </Card>
      </div>

      <Card title="Danger zone" subtitle="Permanent actions on your account.">
        <div className="danger-zone">
          <div>
            <strong>Delete my account</strong>
            <p className="muted small">
              Your profile, contacts, notifications and monitoring data are removed. Community reports and incidents you submitted are kept for
              continuity but are no longer linked to your identity. You cannot delete the last active admin account while signed in as that admin.
            </p>
          </div>
          <Button variant="danger" icon="trash" onClick={openDelete}>
            Delete account
          </Button>
        </div>
      </Card>

      <Modal
        open={deleteOpen}
        title="Delete your account?"
        onClose={() => (deleteBusy ? undefined : setDeleteOpen(false))}
        footer={
          <>
            <Button variant="ghost" disabled={deleteBusy} onClick={() => setDeleteOpen(false)}>
              Keep my account
            </Button>
            <Button variant="danger" icon="trash" loading={deleteBusy} onClick={() => void deleteAccount()}>
              Delete permanently
            </Button>
          </>
        }
      >
        <p>
          This cannot be undone. Reports and incidents you created stay in the community workspace without your name attached. Enter your password
          to confirm it is really you.
        </p>
        <Field label="Password" htmlFor="delete-password" error={deleteError ?? undefined} required>
          <input
            id="delete-password"
            className="input"
            type="password"
            autoComplete="current-password"
            value={deletePassword}
            onChange={(e) => setDeletePassword(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') void deleteAccount()
            }}
          />
        </Field>
      </Modal>
    </div>
  )
}
