import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowLeft, Bell, BellOff, Check, Mail, Settings } from 'lucide-react'
import { api } from '../api'
import { Timestamp } from './Timestamp'
import type { ProducerRequestNotice, NotificationItem, NotificationPrefs, NotificationView } from '../types'
import { errorMessage } from '../utils'

interface Props {
  /** Bumped when the server says this person has a new notification. */
  refreshKey: number
  onRequests: (requests: ProducerRequestNotice[]) => void
  /** Go to what the notification is about. */
  onOpen: (n: NotificationItem) => void
}

export function NotificationBell({ refreshKey, onOpen, onRequests }: Props) {
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<NotificationItem[]>([])
  const [view, setView] = useState<NotificationView>('all')
  const [more, setMore] = useState(false)
  const [loading, setLoading] = useState(false)
  const [unread, setUnread] = useState(0)
  const [enabled, setEnabled] = useState(true)
  const [showSettings, setShowSettings] = useState(false)
  const [prefs, setPrefs] = useState<NotificationPrefs | null>(null)
  const [savingPrefs, setSavingPrefs] = useState(false)
  const [err, setErr] = useState('')
  const boxRef = useRef<HTMLDivElement>(null)
  const loadSeqRef = useRef(0)

  const load = useCallback((before?: number) => {
    const seq = ++loadSeqRef.current
    setLoading(true)
    setErr('')
    api
      .listNotifications(view, before)
      .then((r) => {
        if (seq !== loadSeqRef.current) return
        setItems(cur => before ? [...cur, ...r.notifications] : r.notifications)
        setMore(r.has_more)
        onRequests(r.producer_requests ?? [])
        setUnread(r.unread)
        setEnabled(r.enabled)
      })
      .catch(ex => {
        if (seq === loadSeqRef.current) setErr(errorMessage(ex, 'Could not load notifications.'))
      })
      .finally(() => { if (seq === loadSeqRef.current) setLoading(false) })
  }, [view, onRequests])

  useEffect(() => {
    load()
    const resume = () => {
      if (!document.hidden) load()
    }
    document.addEventListener('visibilitychange', resume)
    return () => {
      ++loadSeqRef.current
      document.removeEventListener('visibilitychange', resume)
    }
  }, [load, refreshKey])

  // Close when clicking outside or pressing Escape.
  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false)
    }
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  const openSettings = async () => {
    setShowSettings(true)
    setErr('')
    try {
      setPrefs(await api.getNotificationPrefs())
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not load settings.'))
    }
  }

  const savePrefs = async (change: { enabled?: boolean; show_review_views?: boolean; kinds?: Record<string, boolean> }) => {
    if (savingPrefs) return
    setSavingPrefs(true)
    setErr('')
    try {
      const next = await api.saveNotificationPrefs(change)
      setPrefs(next)
      setEnabled(next.enabled)
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not save.'))
    } finally {
      setSavingPrefs(false)
    }
  }

  const click = (n: NotificationItem) => {
    setOpen(false)
    onOpen(n)
    if (!n.read) {
      api
        .markNotificationsRead({ ids: [n.id] })
        .then((r) => {
          setUnread(r.unread)
          setItems(cur => view === 'unread' ? cur.filter(x => x.id !== n.id)
            : cur.map(x => x.id === n.id ? { ...x, read: true } : x))
        })
        .catch(() => {})
    }
  }

  const markAll = async () => {
    try {
      const r = await api.markNotificationsRead({ all: true })
      setUnread(r.unread)
      load()
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not mark notifications read.'))
    }
  }

  const markUnread = async (id: number) => {
    try {
      const r = await api.markNotificationsRead({ ids: [id], unread: true })
      setUnread(r.unread)
      setItems(cur => cur.map(n => n.id === id ? { ...n, read: false } : n))
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not mark notification unread.'))
    }
  }

  return (
    <div className="notif" ref={boxRef}>
      <button
        type="button"
        className="btn ghost notif-bell"
        onClick={() => {
          const next = !open
          setOpen(next)
          setShowSettings(false)
          if (next) load()
        }}
        title={enabled ? 'Notifications' : 'Notifications are off'}
        aria-label={unread ? `Notifications, ${unread} unread` : 'Notifications'}
        aria-expanded={open}
      >
        {enabled ? <Bell size={15} /> : <BellOff size={15} />}
        {unread > 0 && <span className="notif-count">{unread > 99 ? '99+' : unread}</span>}
      </button>

      {open && (
        <div className="notif-panel" role="dialog" aria-label="Notifications">
          {showSettings ? (
            <>
              <div className="notif-head">
                <button type="button" className="btn ghost sm" onClick={() => setShowSettings(false)} aria-label="Back">
                  <ArrowLeft size={13} />
                </button>
                <strong>Notification settings</strong>
              </div>
              <div className="notif-settings">
                {!prefs && !err && <div className="muted">Loading…</div>}
                {prefs && (
                  <>
                    <label className="notif-toggle master">
                      <input
                        type="checkbox"
                        checked={prefs.enabled}
                        disabled={savingPrefs}
                        onChange={(e) => savePrefs({ enabled: e.target.checked })}
                      />
                      <span>
                        <strong>Notifications on</strong>
                        <span className="muted">Turn off to stop all new notifications. Your choices below are kept.</span>
                      </span>
                    </label>
                    <label className="notif-toggle master">
                      <input type="checkbox" checked={prefs.show_review_views} disabled={savingPrefs}
                        onChange={e => savePrefs({ show_review_views: e.target.checked })} />
                      <span>
                        <strong>Show when I open reviews</strong>
                        <span className="muted">Share your name and first open time with the game owner. Turning this off removes your past views.</span>
                      </span>
                    </label>
                    {prefs.kinds.map((k) => (
                      <label key={k.key} className={`notif-toggle ${prefs.enabled ? '' : 'disabled'}`}>
                        <input
                          type="checkbox"
                          checked={k.on}
                          disabled={!prefs.enabled || savingPrefs}
                          onChange={(e) => savePrefs({ kinds: { [k.key]: e.target.checked } })}
                        />
                        <span>
                          <strong>{k.label}</strong>
                          <span className="muted">{k.description}</span>
                        </span>
                      </label>
                    ))}
                  </>
                )}
                {err && (
                  <div role="alert" style={{ color: 'var(--red)', fontSize: 12 }}>
                    {err}
                  </div>
                )}
              </div>
            </>
          ) : (
            <>
              <div className="notif-head">
                <strong>Notifications</strong>
                <span style={{ marginLeft: 'auto', display: 'flex', gap: 4 }}>
                  {unread > 0 && view !== 'mentions' && (
                    <button type="button" className="btn ghost sm" onClick={markAll} title="Mark all as read">
                      <Check size={12} /> Mark all read
                    </button>
                  )}
                  <button type="button" className="btn ghost sm" onClick={openSettings} title="Notification settings" aria-label="Notification settings">
                    <Settings size={13} />
                  </button>
                </span>
              </div>
              <div className="notif-filters" role="group" aria-label="Filter notifications">
                {(['all', 'unread', 'mentions'] as const).map(key => (
                  <button type="button" key={key} aria-pressed={view === key} onClick={() => {
                    if (view === key) return
                    setItems([])
                    setMore(false)
                    setView(key)
                  }}>
                    {{ all: 'All', unread: 'Unread', mentions: 'Mentions' }[key]}
                    {key === 'unread' && unread > 0 && <span>{unread}</span>}
                  </button>
                ))}
              </div>
              {err && (
                <div role="alert" style={{ color: 'var(--red)', fontSize: 12, padding: '6px 12px' }}>
                  {err}
                </div>
              )}
              {!enabled && (
                <div className="notif-off">
                  Notifications are off.{' '}
                  <button type="button" className="link-btn" onClick={openSettings}>
                    Change in settings
                  </button>
                </div>
              )}
              <div className="notif-list" key={view} aria-busy={loading}>
                {items.length === 0 ? (
                  !err && <div className="muted notif-empty">{loading ? 'Loading…' : {
                    all: 'Nothing yet. Replies, mentions and new reviews show up here.',
                    unread: 'You’re all caught up.',
                    mentions: 'No mentions yet.',
                  }[view]}</div>
                ) : (
                  items.map((n) => (
                    <div key={n.id} className="notif-row">
                      <button type="button" className={`notif-item ${n.read ? '' : 'unread'}`} onClick={() => click(n)}>
                        <span className="notif-title">{n.title}</span>
                        {n.body && <span className="notif-body">{n.body}</span>}
                      </button>
                      <span className="notif-meta">
                        {n.project_slug && <span className="mono">{n.project_slug}</span>}
                        <Timestamp iso={n.created_at} />
                      </span>
                      {n.read && <button type="button" className="btn ghost sm notif-unread" title="Mark unread"
                        aria-label={'Mark unread: ' + n.title} onClick={() => markUnread(n.id)}><Mail size={15} /></button>}
                    </div>
                  ))
                )}
                {more && items.length > 0 && <button type="button" className="btn ghost notif-more"
                  disabled={loading} onClick={() => load(items[items.length - 1].id)}>
                  {loading ? 'Loading…' : 'Show older notifications'}
                </button>}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  )
}
