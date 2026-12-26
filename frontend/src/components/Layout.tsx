import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useOffline } from '../context/OfflineContext'
import { useToast } from '../context/ToastContext'
import { api, errorMessage, type NotificationListOut, type NotificationOut } from '../lib/client'
import { timeAgo } from '../lib/format'
import { Icon, type IconName } from './Icons'
import { Badge, Button, Modal } from './ui'

interface NavItem {
  to: string
  label: string
  icon: IconName
  end?: boolean
  adminOnly?: boolean
  badge?: number
}

interface NavSection {
  section: string
  items: NavItem[]
}

const PAGE_TITLES: Record<string, string> = {
  '/': 'Dashboard',
  '/monitor': 'Live Monitor',
  '/map': 'Risk Map',
  '/emergency': 'Emergency',
  '/report': 'Report a Hazard',
  '/near-miss': 'Near-miss Journal',
  '/rider': 'Rider Safety',
  '/history': 'My History',
  '/analytics': 'Analytics',
  '/admin': 'Admin & ML',
  '/settings': 'Settings',
}

export function Layout() {
  const { user, logout } = useAuth()
  const { online, queue, flushing, flush, remove } = useOffline()
  const { notify } = useToast()
  const navigate = useNavigate()
  const location = useLocation()
  const [mobileNav, setMobileNav] = useState(false)
  const [bellOpen, setBellOpen] = useState(false)
  const [queueOpen, setQueueOpen] = useState(false)
  const [notifications, setNotifications] = useState<NotificationListOut | null>(null)
  const [notifLoading, setNotifLoading] = useState(false)
  const [markingAll, setMarkingAll] = useState(false)
  const bellRef = useRef<HTMLDivElement | null>(null)

  const isAdmin = user?.role === 'admin'

  const sections = useMemo<NavSection[]>(() => {
    const all: NavSection[] = [
      {
        section: 'Operate',
        items: [
          { to: '/', label: 'Dashboard', icon: 'dashboard', end: true },
          { to: '/monitor', label: 'Live Monitor', icon: 'pulse' },
          { to: '/map', label: 'Risk Map', icon: 'map' },
          { to: '/emergency', label: 'Emergency', icon: 'phone' },
        ],
      },
      {
        section: 'Community',
        items: [
          { to: '/report', label: 'Report Hazard', icon: 'alert' },
          { to: '/near-miss', label: 'Near-miss Journal', icon: 'near' },
          { to: '/rider', label: 'Rider Safety', icon: 'rider' },
          { to: '/history', label: 'My History', icon: 'history' },
        ],
      },
      {
        section: 'Insights',
        items: [
          { to: '/analytics', label: 'Analytics', icon: 'analytics', adminOnly: true },
          { to: '/admin', label: 'Admin & ML', icon: 'admin', adminOnly: true },
          { to: '/settings', label: 'Settings', icon: 'settings' },
        ],
      },
    ]
    return all
      .map((section) => ({ ...section, items: section.items.filter((item) => !item.adminOnly || isAdmin) }))
      .filter((section) => section.items.length > 0)
  }, [isAdmin])

  const loadNotifications = useCallback(async () => {
    try {
      const data = await api.get<NotificationListOut>('/api/notifications?limit=20')
      setNotifications(data)
    } catch {}
  }, [])

  useEffect(() => {
    void loadNotifications()
    const timer = window.setInterval(() => void loadNotifications(), 45000)
    return () => window.clearInterval(timer)
  }, [loadNotifications, location.pathname])

  useEffect(() => {
    setMobileNav(false)
    setBellOpen(false)
  }, [location.pathname])

  useEffect(() => {
    if (!bellOpen) return
    const onDown = (event: MouseEvent) => {
      if (bellRef.current && !bellRef.current.contains(event.target as Node)) setBellOpen(false)
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') setBellOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [bellOpen])

  const openBell = () => {
    setBellOpen((value) => !value)
    setNotifLoading(true)
    void loadNotifications().finally(() => setNotifLoading(false))
  }

  const markRead = async (item: NotificationOut) => {
    if (item.read_at) return
    try {
      const updated = await api.post<NotificationOut>(`/api/notifications/${item.id}/read`)
      setNotifications((current) =>
        current
          ? {
              ...current,
              unread: Math.max(0, current.unread - 1),
              items: current.items.map((entry) => (entry.id === item.id ? updated : entry)),
            }
          : current,
      )
    } catch (error) {
      notify(errorMessage(error), 'error')
    }
  }

  const markAllRead = async () => {
    setMarkingAll(true)
    try {
      await api.post('/api/notifications/read-all')
      const stamp = new Date().toISOString()
      setNotifications((current) =>
        current
          ? { ...current, unread: 0, items: current.items.map((entry) => ({ ...entry, read_at: entry.read_at ?? stamp })) }
          : current,
      )
      notify('All notifications marked as read.', 'success')
    } catch (error) {
      notify(errorMessage(error), 'error')
    } finally {
      setMarkingAll(false)
    }
  }

  const handleLogout = () => {
    logout()
    navigate('/login', { replace: true })
  }

  const unread = notifications?.unread ?? 0
  const pageTitle = PAGE_TITLES[location.pathname] ?? 'ROADGUARD AI'

  const queueModal = (
    <Modal
      open={queueOpen}
      title={`Offline queue (${queue.length})`}
      onClose={() => setQueueOpen(false)}
      footer={
        <>
          <Button variant="ghost" onClick={() => setQueueOpen(false)}>
            Close
          </Button>
          <Button variant="primary" icon="refresh" loading={flushing} disabled={!queue.length || !online} onClick={() => void flush()}>
            Sync now
          </Button>
        </>
      }
    >
      {!queue.length ? (
        <p className="muted">Nothing queued. Reports created while offline are stored on this device and synced when you reconnect.</p>
      ) : (
        <div className="stack">
          <p className="muted small">
            These items exist only in this browser until synced. {online ? 'You are online — sync to upload.' : 'You are offline — they will sync automatically when the connection returns.'}
          </p>
          {queue.map((item) => (
            <div className="queue-item" key={item.id}>
              <div>
                <strong>{item.label}</strong>
                <div className="muted small">
                  {item.kind.replace('_', ' ')} · queued {timeAgo(new Date(item.createdAt).toISOString())}
                  {item.attempts > 0 ? ` · ${item.attempts} failed attempt${item.attempts === 1 ? '' : 's'}` : ''}
                </div>
                {item.lastError && <div className="field-error-text">{item.lastError}</div>}
              </div>
              <button type="button" className="icon-btn" aria-label={`Remove ${item.label} from queue`} onClick={() => remove(item.id)}>
                <Icon name="trash" size={16} />
              </button>
            </div>
          ))}
        </div>
      )}
    </Modal>
  )

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileNav ? 'open' : ''}`}>
        <div className="brand">
          <span className="brand-mark">
            <Icon name="shield" size={22} />
          </span>
          <div>
            <div className="brand-name">ROADGUARD<span>AI</span></div>
            <div className="brand-tag">Prevent. Protect. Rescue.</div>
          </div>
          <button type="button" className="icon-btn sidebar-close" onClick={() => setMobileNav(false)} aria-label="Close navigation">
            <Icon name="close" size={18} />
          </button>
        </div>

        <nav className="nav" aria-label="Main navigation">
          {sections.map((section) => (
            <div className="nav-section" key={section.section}>
              <div className="nav-label">{section.section}</div>
              {section.items.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  end={item.end}
                  className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
                >
                  <Icon name={item.icon} size={18} />
                  <span>{item.label}</span>
                </NavLink>
              ))}
            </div>
          ))}
        </nav>

        <div className="sidebar-foot">
          <div className="demo-chip">
            <span className="demo-dot" aria-hidden="true" />
            Demo workspace · synthetic data
          </div>
          <div className="user-card">
            <span className="avatar" aria-hidden="true">
              {user?.name?.slice(0, 1).toUpperCase() ?? '?'}
            </span>
            <div className="user-meta">
              <strong>{user?.name}</strong>
              <span>{user?.email}</span>
            </div>
            <button type="button" className="icon-btn" onClick={handleLogout} aria-label="Sign out" title="Sign out">
              <Icon name="logout" size={17} />
            </button>
          </div>
        </div>
      </aside>

      {mobileNav && <div className="sidebar-scrim" onClick={() => setMobileNav(false)} role="presentation" />}

      <div className="main-col">
        <header className="topbar">
          <div className="topbar-left">
            <button type="button" className="icon-btn mobile-menu" onClick={() => setMobileNav(true)} aria-label="Open navigation">
              <Icon name="menu" size={20} />
            </button>
            <span className="topbar-title">{pageTitle}</span>
            {isAdmin && <Badge tone="info">Admin</Badge>}
          </div>
          <div className="topbar-right">
            {!online && (
              <span className="conn-chip offline">
                <Icon name="wifiOff" size={14} /> Offline
              </span>
            )}
            {queue.length > 0 && (
              <button type="button" className="conn-chip queued" onClick={() => setQueueOpen(true)}>
                <Icon name="upload" size={14} /> {queue.length} queued
              </button>
            )}
            <a href="tel:112" className="btn btn-danger btn-sm call-btn" title="Call India's national emergency number 112">
              <Icon name="phone" size={14} />
              <span>112</span>
            </a>
            <div className="bell-wrap" ref={bellRef}>
              <button
                type="button"
                className={`icon-btn bell-btn ${bellOpen ? 'active' : ''}`}
                onClick={openBell}
                aria-label={`Notifications${unread ? `, ${unread} unread` : ''}`}
                aria-expanded={bellOpen}
              >
                <Icon name="bell" size={19} />
                {unread > 0 && <span className="bell-badge">{unread > 9 ? '9+' : unread}</span>}
              </button>
              {bellOpen && (
                <div className="notif-panel" role="dialog" aria-label="Notifications">
                  <div className="notif-head">
                    <div>
                      <strong>Notifications</strong>
                      <span className="muted small"> {unread} unread</span>
                    </div>
                    <Button variant="ghost" size="sm" loading={markingAll} disabled={!unread} onClick={() => void markAllRead()}>
                      Mark all read
                    </Button>
                  </div>
                  <div className="notif-list">
                    {notifLoading && !notifications && <div className="notif-empty">Loading…</div>}
                    {notifications && notifications.items.length === 0 && <div className="notif-empty">You're all caught up.</div>}
                    {notifications?.items.map((item) => (
                      <button
                        type="button"
                        key={item.id}
                        className={`notif-item ${item.read_at ? '' : 'unread'}`}
                        onClick={() => void markRead(item)}
                      >
                        <span className={`notif-dot sev-${item.severity}`} aria-hidden="true" />
                        <span className="notif-body">
                          <span className="notif-title">{item.title}</span>
                          <span className="notif-msg">{item.message}</span>
                          <span className="notif-meta">
                            {timeAgo(item.created_at)} · {item.channel === 'simulated' ? 'simulated' : item.channel}
                          </span>
                        </span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>
        </header>

        <main className="content">
          {!online && (
            <div className="offline-banner" role="status">
              <Icon name="wifiOff" size={16} />
              <span>
                You are offline. Pages already visited may still open, and reports are queued on this device.
                {queue.length > 0 ? ` (${queue.length} queued)` : ''}
              </span>
              {queue.length > 0 && (
                <Button size="sm" variant="secondary" onClick={() => setQueueOpen(true)}>
                  View queue
                </Button>
              )}
            </div>
          )}
          {online && queue.length > 0 && (
            <div className="offline-banner queued" role="status">
              <Icon name="upload" size={16} />
              <span>{queue.length} queued report{queue.length === 1 ? '' : 's'} waiting to sync.</span>
              <Button size="sm" variant="secondary" loading={flushing} onClick={() => void flush()}>
                Sync now
              </Button>
            </div>
          )}
          <Outlet />
          <footer className="app-foot">
            ROADGUARD AI · Prevent. Protect. Rescue. · Demo build with synthetic data — not a substitute for emergency services. In a real emergency, call <a href="tel:112">112</a>.
          </footer>
        </main>
      </div>
      {queueModal}
    </div>
  )
}
