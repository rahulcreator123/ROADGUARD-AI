import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useToast } from '../context/ToastContext'
import { api, errorMessage, type ContactOut, type SettingsOut } from '../lib/client'
import { CLASSIFICATION_LABELS, fmtDateTime, PATTERN_LABELS, pct, timeAgo } from '../lib/format'
import { Icon } from '../components/Icons'
import { Badge, Button, Card, EmptyState, ErrorBlock, Field, LoadingBlock, PageHeader, StatCard } from '../components/ui'

interface RiderAnalytics {
  generated_at: string
  user: { id: number; name: string; email: string }
  reports: { hazards: number; near_misses: number }
  incidents: { total: number; active: number; by_status: Record<string, number> }
  sensors: {
    sessions_total: number
    sessions_active: number
    events_last_30d: number
    anomalies_last_30d: number
    by_classification_last_30d: Record<string, number>
    last_session: { session_id: string; source: string; status: string; window_count: number; anomaly_count: number; started_at: string } | null
    last_event: { public_id: string; classification: string; suspicion_score: number; suspicion_level: string; needs_confirmation: boolean; created_at: string } | null
  }
  recent_near_miss_patterns: Record<string, number>
  notifications_unread: number
  emergency_contacts: number
  safety_settings: { sensor_monitoring_consent: boolean; location_permission_ack: boolean }
  disclaimer: string
}

export function RiderSafetyPage() {
  const { settings, setSettings } = useAuth()
  const { notify } = useToast()
  const [contacts, setContacts] = useState<ContactOut[] | null>(null)
  const [contactsError, setContactsError] = useState<string | null>(null)
  const [analytics, setAnalytics] = useState<RiderAnalytics | null>(null)
  const [analyticsError, setAnalyticsError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [settingsBusy, setSettingsBusy] = useState<string | null>(null)
  const [settingsError, setSettingsError] = useState<string | null>(null)

  const [contactName, setContactName] = useState('')
  const [contactPhone, setContactPhone] = useState('')
  const [contactRelation, setContactRelation] = useState('Family')
  const [contactNotify, setContactNotify] = useState(true)
  const [contactBusy, setContactBusy] = useState(false)
  const [contactFormError, setContactFormError] = useState<string | null>(null)
  const [deletingId, setDeletingId] = useState<number | null>(null)

  const loadAll = useCallback(async () => {
    setLoading(true)
    setContactsError(null)
    setAnalyticsError(null)
    const [contactResult, analyticsResult] = await Promise.allSettled([
      api.get<ContactOut[]>('/api/users/me/contacts'),
      api.get<RiderAnalytics>('/api/analytics/rider'),
    ])
    if (contactResult.status === 'fulfilled') setContacts(contactResult.value)
    else setContactsError(errorMessage(contactResult.reason))
    if (analyticsResult.status === 'fulfilled') setAnalytics(analyticsResult.value)
    else setAnalyticsError(errorMessage(analyticsResult.reason))
    setLoading(false)
  }, [])

  useEffect(() => {
    void loadAll()
  }, [loadAll])

  const reloadAnalytics = () => {
    api
      .get<RiderAnalytics>('/api/analytics/rider')
      .then(setAnalytics)
      .catch(() => undefined)
  }

  const updateSetting = async (key: keyof SettingsOut, value: boolean) => {
    if (!settings) return
    setSettingsError(null)
    setSettingsBusy(key)
    try {
      const updated = await api.patch<SettingsOut>('/api/users/me/settings', { [key]: value })
      setSettings(updated)
      notify(
        key === 'sensor_monitoring_consent'
          ? updated.sensor_monitoring_consent
            ? 'Sensor monitoring consent granted. Live sessions are now available in Live Monitor.'
            : 'Sensor monitoring consent withdrawn. Live sessions are disabled until you opt in again.'
          : updated.location_permission_ack
            ? 'Location-permission notice acknowledged. Live windows may include GPS when you start a capture.'
            : 'Location acknowledgement withdrawn. Live windows will be sent without GPS.',
        'success',
      )
      reloadAnalytics()
    } catch (err) {
      setSettingsError(errorMessage(err))
      notify(errorMessage(err), 'error')
    } finally {
      setSettingsBusy(null)
    }
  }

  const addContact = async (event: FormEvent) => {
    event.preventDefault()
    setContactFormError(null)
    if (contactName.trim().length < 2) {
      setContactFormError('Enter the contact’s name (at least 2 characters).')
      return
    }
    if (contactPhone.trim().length < 6) {
      setContactFormError('Enter a valid phone number (at least 6 characters).')
      return
    }
    if (contactRelation.trim().length < 2) {
      setContactFormError('Enter a relation, e.g. Family, Spouse, Friend.')
      return
    }
    setContactBusy(true)
    try {
      const created = await api.post<ContactOut>('/api/users/me/contacts', {
        name: contactName.trim(),
        phone: contactPhone.trim(),
        relation: contactRelation.trim(),
        notify_on_incident: contactNotify,
      })
      setContacts((current) => [...(current ?? []), created])
      setContactName('')
      setContactPhone('')
      setContactRelation('Family')
      setContactNotify(true)
      notify(`${created.name} added as an emergency contact (simulated notifications only).`, 'success')
      reloadAnalytics()
    } catch (err) {
      setContactFormError(errorMessage(err))
    } finally {
      setContactBusy(false)
    }
  }

  const removeContact = async (contact: ContactOut) => {
    setDeletingId(contact.id)
    try {
      await api.delete(`/api/users/me/contacts/${contact.id}`)
      setContacts((current) => (current ?? []).filter((entry) => entry.id !== contact.id))
      notify(`${contact.name} removed from emergency contacts.`, 'success')
      reloadAnalytics()
    } catch (err) {
      notify(errorMessage(err), 'error')
    } finally {
      setDeletingId(null)
    }
  }

  const ackOn = Boolean(settings?.location_permission_ack)
  const consentOn = Boolean(settings?.sensor_monitoring_consent)
  const maxEvents = analytics ? Math.max(1, ...Object.values(analytics.sensors.by_classification_last_30d)) : 1

  return (
    <div className="page">
      <PageHeader
        eyebrow="Protect · consent & care"
        title="Rider Safety"
        subtitle="You decide whether sensors and location are ever used. Set up the people we should simulate-notify if something happens, and review your personal safety snapshot."
        actions={
          <Link to="/monitor" className="btn btn-secondary btn-md">
            <Icon name="pulse" size={16} />
            <span>Open Live Monitor</span>
          </Link>
        }
      />

      <div className="rider-hero">
        <div className="rider-hero-copy">
          <span className="eyebrow">Real emergency? Skip the app.</span>
          <h2>Call 112. Then let ROADGUARD AI support the response.</h2>
          <p>
            ROADGUARD AI never contacts real emergency services. In India, dial <strong>112</strong> for police, fire or ambulance.
            Use the Emergency desk here to organise information and simulate a dispatch workflow once you are safe.
          </p>
          <div className="row gap wrap">
            <a href="tel:112" className="btn btn-danger btn-lg">
              <Icon name="phone" size={18} />
              <span>Call 112</span>
            </a>
            <Link to="/emergency" className="btn btn-secondary btn-lg">
              <Icon name="alert" size={18} />
              <span>Open Emergency desk</span>
            </Link>
          </div>
        </div>
        <span className="rider-hero-art" aria-hidden="true">
          <Icon name="shield" size={104} strokeWidth={1.1} />
        </span>
      </div>

      <div className="grid-2">
        <Card
          title="Sensor & location consent"
          subtitle="Off by default for new accounts. Changing these switches is logged for transparency."
        >
          {loading && !settings ? (
            <LoadingBlock />
          ) : (
            <div className="stack">
              <div className="switch-row">
                <div>
                  <div className="switch-title">Location-permission acknowledgement</div>
                  <p className="muted small">
                    I understand that if I start a live capture with this on, my browser may share GPS coordinates with sensor windows and incidents.
                    Turning this on does not start location tracking by itself. GPS is optional for live windows.
                  </p>
                  <span className="muted small">Currently {ackOn ? 'acknowledged' : 'not acknowledged'}.</span>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={ackOn}
                  aria-label="Location-permission acknowledgement"
                  className={`switch ${ackOn ? 'on' : ''}`}
                  disabled={settingsBusy !== null}
                  onClick={() => void updateSetting('location_permission_ack', !ackOn)}
                >
                  <span className="switch-knob" />
                </button>
              </div>

              <div className={`switch-row ${!ackOn && !consentOn ? 'switch-locked' : ''}`}>
                <div>
                  <div className="switch-title">Sensor monitoring consent {consentOn && <Badge tone="success">active</Badge>}</div>
                  <p className="muted small">
                    I consent to ROADGUARD AI reading my device's accelerometer and gyroscope while I run a live monitoring session.
                    A session only starts when I tap Start in Live Monitor and I can stop it at any time. Processing happens on this server;
                    no audio, camera or contacts are accessed.
                  </p>
                  {!ackOn && !consentOn && <span className="muted small">Acknowledge the location-permission notice above to enable this switch.</span>}
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={consentOn}
                  aria-label="Sensor monitoring consent"
                  className={`switch ${consentOn ? 'on' : ''}`}
                  disabled={settingsBusy !== null || (!consentOn && !ackOn)}
                  onClick={() => void updateSetting('sensor_monitoring_consent', !consentOn)}
                >
                  <span className="switch-knob" />
                </button>
              </div>

              {settingsError && (
                <div className="form-error" role="alert">
                  <Icon name="alert" size={16} />
                  <span>{settingsError}</span>
                </div>
              )}

              <div className="callout callout-neutral compact">
                <Icon name="info" size={16} />
                <div>
                  Sensor fusion is a <strong>false-alarm-aware signal</strong>, not a medical device or crash diagnosis. A single unusual motion never
                  declares an accident; you confirm every incident before simulated dispatch. You can withdraw consent whenever you like — active live capture stops on your next Stop session.
                </div>
              </div>
              <div className="row gap wrap">
                <Link to="/settings" className="btn btn-ghost btn-sm">
                  More privacy & data settings
                </Link>
              </div>
            </div>
          )}
        </Card>

        <Card
          title="Emergency contacts"
          subtitle={`${contacts?.length ?? 0} saved · simulated notifications only — no real SMS or call is ever sent.`}
        >
          {loading && contacts === null ? (
            <LoadingBlock />
          ) : contactsError && contacts === null ? (
            <ErrorBlock message={contactsError} onRetry={() => void loadAll()} />
          ) : (
            <div className="stack">
              {(contacts ?? []).length === 0 ? (
                <EmptyState icon="user" title="No emergency contacts yet" hint="Add someone you trust. During simulated dispatch they appear as 'notified (simulated)' in the incident timeline." />
              ) : (
                <div className="contact-list">
                  {(contacts ?? []).map((contact) => (
                    <div className="contact-item" key={contact.id}>
                      <span className="avatar small" aria-hidden="true">
                        {contact.name.slice(0, 1).toUpperCase()}
                      </span>
                      <div className="contact-main">
                        <strong>{contact.name}</strong>
                        <span className="muted small">
                          {contact.relation} · {contact.phone}
                        </span>
                      </div>
                      <Badge tone={contact.notify_on_incident ? 'success' : 'neutral'}>{contact.notify_on_incident ? 'sim-notify on' : 'not notified'}</Badge>
                      <button
                        type="button"
                        className="icon-btn"
                        aria-label={`Remove ${contact.name}`}
                        disabled={deletingId === contact.id}
                        onClick={() => void removeContact(contact)}
                      >
                        <Icon name="trash" size={16} />
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <form className="contact-form" onSubmit={addContact} noValidate>
                <h3 className="mini-head">Add an emergency contact</h3>
                <div className="form-grid">
                  <Field label="Name" htmlFor="contact-name" required>
                    <input id="contact-name" className="input" type="text" value={contactName} onChange={(e) => setContactName(e.target.value)} placeholder="e.g. Karthik" maxLength={80} />
                  </Field>
                  <Field label="Phone" htmlFor="contact-phone" required>
                    <input id="contact-phone" className="input" type="tel" value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} placeholder="+91 98400 00000" maxLength={20} />
                  </Field>
                  <Field label="Relation" htmlFor="contact-relation" required>
                    <input id="contact-relation" className="input" type="text" value={contactRelation} onChange={(e) => setContactRelation(e.target.value)} placeholder="Family" maxLength={40} />
                  </Field>
                </div>
                <label className="check">
                  <input type="checkbox" checked={contactNotify} onChange={(e) => setContactNotify(e.target.checked)} />
                  <span>Show this contact as “notified (simulated)” when I escalate an incident</span>
                </label>
                {contactFormError && (
                  <div className="form-error" role="alert">
                    <Icon name="alert" size={16} />
                    <span>{contactFormError}</span>
                  </div>
                )}
                <Button type="submit" variant="primary" icon="plus" loading={contactBusy}>
                  Add contact
                </Button>
              </form>
            </div>
          )}
        </Card>
      </div>

      <Card
        title="Your safety snapshot"
        subtitle="Personal activity summary from your account's synthetic demo data."
        actions={
          <Button size="sm" variant="ghost" icon="refresh" onClick={() => void loadAll()}>
            Refresh
          </Button>
        }
      >
        {analyticsError && !analytics ? (
          <ErrorBlock message={analyticsError} onRetry={() => void loadAll()} />
        ) : analytics ? (
          <div className="stack">
            <div className="stat-grid stat-grid-6">
              <StatCard label="Hazards reported" value={analytics.reports.hazards} icon="alert" />
              <StatCard label="Near-misses logged" value={analytics.reports.near_misses} icon="near" />
              <StatCard label="Active incidents" value={analytics.incidents.active} hint={`${analytics.incidents.total} lifetime`} icon="phone" tone={analytics.incidents.active > 0 ? 'warn' : 'success'} />
              <StatCard label="Sensor events (30 d)" value={analytics.sensors.events_last_30d} hint={`${analytics.sensors.anomalies_last_30d} anomaly-flagged`} icon="pulse" />
              <StatCard label="Unread notifications" value={analytics.notifications_unread} icon="bell" tone={analytics.notifications_unread > 0 ? 'warn' : 'neutral'} />
              <StatCard label="Emergency contacts" value={analytics.emergency_contacts} icon="user" />
            </div>

            <div className="grid-2">
              <div>
                <h3 className="mini-head">Sensor classifications in the last 30 days</h3>
                {Object.keys(analytics.sensors.by_classification_last_30d).length === 0 ? (
                  <p className="muted small">No sensor windows in the last 30 days. Run a session in Live Monitor to populate this chart.</p>
                ) : (
                  <div className="prob-list">
                    {Object.entries(analytics.sensors.by_classification_last_30d)
                      .sort((a, b) => b[1] - a[1])
                      .map(([classification, count]) => (
                        <div className="prob-row" key={classification}>
                          <span className="prob-label">{CLASSIFICATION_LABELS[classification] ?? classification}</span>
                          <div className="meter">
                            <div className="meter-fill bg-info" style={{ width: `${(count / maxEvents) * 100}%` }} />
                          </div>
                          <span className="prob-value mono">{count}</span>
                        </div>
                      ))}
                  </div>
                )}
                {analytics.sensors.last_event && (
                  <p className="muted small">
                    Last window {analytics.sensors.last_event.public_id}: {CLASSIFICATION_LABELS[analytics.sensors.last_event.classification] ?? analytics.sensors.last_event.classification} · suspicion{' '}
                    {pct(analytics.sensors.last_event.suspicion_score, 0)} · {timeAgo(analytics.sensors.last_event.created_at)}
                  </p>
                )}
              </div>
              <div>
                <h3 className="mini-head">Your recent near-miss patterns</h3>
                {Object.keys(analytics.recent_near_miss_patterns).length === 0 ? (
                  <p className="muted small">No classified near-misses yet. Your journal entries will roll up here.</p>
                ) : (
                  <div className="chips">
                    {Object.entries(analytics.recent_near_miss_patterns).map(([pattern, count]) => (
                      <span className="chip" key={pattern}>
                        {PATTERN_LABELS[pattern] ?? pattern} × {count}
                      </span>
                    ))}
                  </div>
                )}
                <h3 className="mini-head">Last monitoring session</h3>
                {analytics.sensors.last_session ? (
                  <p className="muted small">
                    <span className="mono">{analytics.sensors.last_session.session_id}</span> · {analytics.sensors.last_session.source} · {analytics.sensors.last_session.window_count} windows ·{' '}
                    {analytics.sensors.last_session.anomaly_count} anomalies · started {fmtDateTime(analytics.sensors.last_session.started_at)}
                  </p>
                ) : (
                  <p className="muted small">No sessions yet.</p>
                )}
                <p className="muted small">{analytics.disclaimer}</p>
              </div>
            </div>
          </div>
        ) : (
          <LoadingBlock label="Loading your safety snapshot…" />
        )}
      </Card>

      <Card title="If something happens on the road">
        <ol className="step-list">
          <li>
            <strong>Move to safety if you can</strong> and ask a bystander for help. Do not use this app while riding or driving.
          </li>
          <li>
            <strong>Call 112</strong> for real emergencies. Share your exact location and what happened.
          </li>
          <li>
            <strong>Let ROADGUARD AI organise the rest.</strong> Sensors may flag an incident awaiting your confirmation; confirm, add a note, and the demo can simulate dispatch to your contacts and nearby units.
          </li>
          <li>
            <strong>Ask for help manually</strong> from the Emergency desk if no sensor alert appeared — you never need to wait for an algorithm to speak for you.
          </li>
        </ol>
      </Card>
    </div>
  )
}
