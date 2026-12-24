import { useEffect, useState } from 'react'
import { ArrowRightLeft, ClipboardCheck, KeyRound, RefreshCw, Share2 } from 'lucide-react'
import { req } from '../api'
import type { ProjectSummary } from '../types'
import { errorMessage } from '../utils'
import { Timestamp } from './Timestamp'

const categories = {
  access: ['Permissions', KeyRound],
  sharing: ['Sharing', Share2],
  reviews: ['Reviews', ClipboardCheck],
  agents: ['Agent handoffs', ArrowRightLeft],
} as const
type RecordItem = {
  id: number
  category: keyof typeof categories
  actor: string
  project_slug: string
  action: string
  subject: string
  created_at: string
}
type Page = {items: RecordItem[]; next: number | null}

export function ActivityLog({ projects }: { projects: ProjectSummary[] }) {
  const [project, setProject] = useState('')
  const [category, setCategory] = useState('')
  const [page, setPage] = useState<Page>()
  const [before, setBefore] = useState(0)
  const [reload, setReload] = useState(0)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    const params = new URLSearchParams({ project, before: String(before) })
    if (category) params.set('category', category)
    if (!before) setPage(undefined)
    setBusy(true)
    setError('')
    req<Page>('/api/activity-log?' + params, {signal: controller.signal})
      .then(data => {
        if (!controller.signal.aborted) setPage(old => before && old
          ? {items: [...old.items, ...data.items], next: data.next} : data)
      })
      .catch(e => { if (!controller.signal.aborted) setError(errorMessage(e, 'Could not load the log.')) })
      .finally(() => { if (!controller.signal.aborted) setBusy(false) })
    return () => controller.abort()
  }, [project, category, before, reload])
  return <section className="personal-page" aria-label="Activity log">
    <div className="notes-heading">
      <h2>Activity log</h2>
      <select aria-label="Filter log by game" value={project} onChange={e => {setProject(e.target.value); setBefore(0)}}>
        <option value="">All games</option>
        {projects.map(p => <option key={p.slug} value={p.slug}>{p.name}</option>)}
      </select>
      <select aria-label="Filter log by event" value={category} onChange={e => {setCategory(e.target.value); setBefore(0)}}>
        <option value="">All events</option>
        {Object.entries(categories).map(([key,[label]]) => <option key={key} value={key}>{label}</option>)}
      </select>
      <button className="btn sm" disabled={busy} onClick={() => {setBefore(0);setReload(r => r+1)}}>
        <RefreshCw size={14}/> Refresh
      </button>
    </div>
    <p className="muted">Records changes made since ReviewStudio 1.43.9. Link secrets and feedback text stay out of the log.</p>
    {error && <p role="alert" className="error">{error}</p>}
    <div className="panel" aria-busy={busy}>
      {page?.items.map(r => {
        const [label, Icon] = categories[r.category]
        return <div className="log-event" key={r.id}>
          <Icon size={18}/>
          <div className="activity-main">
            <div className="activity-meta">{label} · {r.project_slug || 'Site'} · {r.actor}</div>
            <strong>{r.action}</strong>
            <span className="muted">{r.subject}</span>
          </div>
          <Timestamp iso={r.created_at}/>
        </div>
      })}
      {busy && <p className="personal-empty" role="status">Loading events…</p>}
      {page && !page.items.length && <p className="personal-empty">No matching changes yet.</p>}
    </div>
    {page?.next && <button className="btn" disabled={busy} style={{marginTop:12}} onClick={() => {
      if (error) setReload(r => r+1)
      else setBefore(page.next!)
    }}>Show older events</button>}
  </section>
}
