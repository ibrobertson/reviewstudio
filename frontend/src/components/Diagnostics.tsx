import { useEffect, useState } from 'react'
import { Copy, RefreshCw, Search } from 'lucide-react'
import { req } from '../api'
import { copyTextToClipboard, errorMessage } from '../utils'
import type { AdminProjectRecord } from '../types'
import { StateHistory } from './StateHistory'
import './diagnostics.css'

type Flag = {
  code: string; kind: string; claim_id?: number; worker_run_id?: number; checkpoint_id?: number
  holder_username?: string; holder_user_id?: number; holder_key_id?: number
  feedback_ids?: number[]; prerequisites?: string[]
}
type Entry = {
  id: number; created_at: string; level: string; trace_id: string; operation: string; source: string
  code: string; project: string; elapsed_ms: number | null; status: number | null; version: string
  wo: string; claim_id: number | null; user_id: number | null; key_id: number | null; location: string
  resolved_at: string | null; username: string | null; harness: string | null
  previous_flag: Flag | null; current_flag: Flag | null
}
type Page = {items: Entry[]; next: number | null; days: number; max_rows: number}

function producer(username?: string | null, user?: number | null, key?: number | null, harness?: string | null) {
  return [username && '@'+username, user && 'User '+user, harness, key && 'Key '+key].filter(Boolean).join(' · ')
}

function FlagDetails({flag, label}: {flag: Flag; label?: string}) {
  const holder = producer(flag.holder_username, flag.holder_user_id, flag.holder_key_id)
  const evidence = [flag.worker_run_id && 'Worker run #'+flag.worker_run_id,
    flag.checkpoint_id && 'Checkpoint #'+flag.checkpoint_id,
    flag.feedback_ids?.length && 'Feedback #'+flag.feedback_ids.join(', #'),
    flag.prerequisites?.length && 'Prerequisites '+flag.prerequisites.join(', ')].filter(Boolean).join(' · ')
  return <div className="flag-details">
    {label && <small>{label}</small>}<strong>{flag.code}</strong>
    {flag.claim_id && <div>Checkout #{flag.claim_id}{holder && ' · Held by '+holder}</div>}
    {evidence && <div>{evidence}</div>}
  </div>
}

function FlagEvent({entry}: {entry: Entry}) {
  const {previous_flag: before, current_flag: after} = entry
  const action = !before ? 'Flag raised' : !after ? 'Flag resolved' : 'Flag changed'
  return <div>
    <strong>{entry.wo} · {action}</strong>
    <div className="muted">Observed by {producer(entry.username, entry.user_id, entry.key_id, entry.harness) || 'unknown producer'}</div>
    {before && <FlagDetails flag={before} label={after ? 'Before' : undefined}/>}
    {after && <FlagDetails flag={after} label={before ? 'After' : undefined}/>}
    <div className="muted">{entry.project} · v{entry.version}</div>
  </div>
}

type Issue = Pick<Entry, 'id'|'project'|'code'|'location'|'version'|'created_at'|'trace_id'|'resolved_at'> & {
  total: number; pending: number; first_at: string
}

function BrowserIssues({ projects, project, setProject, trace }: {
  projects: AdminProjectRecord[]
  project: string
  setProject: (slug: string) => void
  trace: (id: string) => void
}) {
  const [page, setPage] = useState<{items: Issue[]; next: number | null}>()
  const [before, setBefore] = useState<number[]>([])
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const endpoint = '/api/admin/browser-issues'
  useEffect(() => {
    const controller = new AbortController()
    const params = new URLSearchParams({project, before: String(before.at(-1) || 0)})
    setPage(undefined)
    setError('')
    req<{items: Issue[]; next: number | null}>(endpoint + '?' + params, {signal:controller.signal})
      .then(result => { if (!controller.signal.aborted) setPage(result) })
      .catch(e => { if (!controller.signal.aborted) setError(errorMessage(e)) })
    return () => controller.abort()
  }, [project, before])

  const resolve = async (issue: Issue) => {
    setSaving(true)
    try {
      await req(endpoint + '/' + issue.id + '/resolve', {method:'POST'})
      setBefore(stack => [...stack])
    } catch (e) { setError(errorMessage(e)) }
    finally { setSaving(false) }
  }
  return <>
    <div className="filters">
      <select aria-label="Game" value={project} onChange={e => { setProject(e.target.value); setBefore([]) }}>
        <option value="">All games and server</option>
        {projects.map(p => <option key={p.slug} value={p.slug}>{p.name}</option>)}
      </select>
      <button className="btn sm" onClick={() => setBefore([])}><RefreshCw size={14}/>Latest</button>
    </div>
    <p className="muted">Grouped by game, version, error code and location. A new occurrence reopens a resolved issue.</p>
    {error && <p role="alert">{error}</p>}
    {!page && !error && <p>Loading browser errors…</p>}
    {page && !page.items.length && <p>No browser errors recorded.</p>}
    {page?.items.map(issue => <article key={issue.id} className="log-row">
      <div><strong className={'log-level ' + (issue.pending ? 'error' : 'info')}>
        {issue.pending ? issue.pending + ' open' : 'Resolved'}
      </strong> {issue.total} {issue.total === 1 ? 'report' : 'reports'}</div>
      <div><strong>{issue.code}</strong> <code>{issue.location}</code>
        <div className="muted">{issue.project || 'No game'} · v{issue.version}</div>
        <div>First {new Date(issue.first_at).toLocaleString()} · Latest {new Date(issue.created_at).toLocaleString()}</div>
        <button className="btn ghost sm" onClick={() => trace(issue.trace_id)}>View latest report</button>
      </div>
      {issue.pending > 0 && <button className="btn sm" disabled={saving} onClick={() => resolve(issue)}>Mark resolved</button>}
    </article>)}
    {(before.length > 0 || page?.next) && <div className="filters">
      <button className="btn sm" disabled={!before.length} onClick={() => setBefore(before.slice(0,-1))}>Newer</button>
      <button className="btn sm" disabled={!page?.next} onClick={() => page?.next && setBefore([...before, page.next])}>Older</button>
    </div>}
  </>
}

export function Diagnostics({projects}: {projects: AdminProjectRecord[]}) {
  const [tab, setTab] = useState<'logs'|'history'|'browser'>('logs')
  const [project, setProject] = useState('')
  const [source, setSource] = useState('')
  const [level, setLevel] = useState('')
  const [search, setSearch] = useState('')
  const [q, setQ] = useState('')
  const [before, setBefore] = useState<number[]>([])
  const [page, setPage] = useState<Page>()
  const [error, setError] = useState('')
  const [copied, setCopied] = useState('')
  useEffect(() => {
    if (tab !== 'logs') {
      setPage(undefined)
      return
    }
    const controller = new AbortController()
    const params = new URLSearchParams({project, level, source, q, before: String(before.at(-1) || 0)})
    setError('')
    setPage(undefined)
    req<Page>('/api/admin/logs?' + params, {signal:controller.signal}).then(setPage).catch(e => {
      if (!controller.signal.aborted) setError(errorMessage(e))
    })
    return () => controller.abort()
  }, [project, level, source, q, before, tab])

  return <section className="logs">
    <div className="log-tabs">
      <button className="btn sm" aria-pressed={tab==='logs'} onClick={()=>setTab('logs')}>Diagnostic log</button>
      <button className="btn sm" aria-pressed={tab==='history'} onClick={()=>setTab('history')}>State history</button>
      <button className="btn sm" aria-pressed={tab==='browser'} onClick={()=>setTab('browser')}>Browser errors</button>
    </div>
    {tab==='browser' ? <BrowserIssues projects={projects} project={project} setProject={slug=>{setProject(slug); setBefore([])}} trace={id=>{
      setLevel(''); setSource('browser'); setSearch(id); setQ(id); setBefore([]); setTab('logs')
    }}/> : tab==='history' ? <StateHistory projects={projects} initial={project} trace={(game,id)=>{
      setProject(game); setLevel(''); setSource(''); setSearch(id); setQ(id); setBefore([]); setTab('logs')
    }}/> : <>
    <form className="filters" onSubmit={e=>{e.preventDefault(); setQ(search); setBefore([])}}>
      <select value={project} aria-label="Game" onChange={e=>{setProject(e.target.value); setBefore([])}}>
        <option value="">All games and server</option>
        {projects.map(p=><option key={p.slug} value={p.slug}>{p.name}</option>)}
      </select>
      <select value={level} aria-label="Severity" onChange={e=>{setLevel(e.target.value); setBefore([])}}>
        <option value="">All levels</option><option value="error">Errors</option>
        <option value="warning">Warnings</option><option value="info">Info</option>
      </select>
      <select value={source} aria-label="Source" onChange={e=>{setSource(e.target.value); setBefore([])}}>
        <option value="">All sources</option>
        <option value="handoff">Handoff flags</option>
        {['http','mcp','browser','checkout','order','background'].map(s=><option key={s} value={s}>{s.toUpperCase()}</option>)}
      </select>
      <input type="search" aria-label="Search diagnostics" placeholder="WO, @user, harness, key:7, code or request ID"
        value={search} onChange={e=>setSearch(e.target.value)} maxLength={128}/>
      <button className="btn sm" type="submit"><Search size={14}/>Search</button>
      <button className="btn sm" type="button" onClick={()=>setBefore([])}><RefreshCw size={14}/>Latest</button>
    </form>
    {error ? <p role="alert">{error}</p> : !page ? <p>Loading events…</p> : <>
      <p className="muted">Newest first · Local time · Up to {page.days} days or {page.max_rows.toLocaleString()} events</p>
      {!page.items.length && <p>No matching events.</p>}
      {page.items.map(r=><article className="log-row" key={r.id}>
        <div><span className={'log-level '+r.level}>{r.level}</span> {r.source} · {new Date(r.created_at).toLocaleString()}</div>
        {r.source === 'handoff' ? <FlagEvent entry={r}/> : <div><strong>{r.code || r.status}</strong> {r.operation}
          <div className="muted">{[r.project, r.wo, r.claim_id && 'Checkout #'+r.claim_id,
            producer(r.username, r.user_id, r.key_id, r.harness), r.code && r.status && 'Status '+r.status,
            r.elapsed_ms != null && r.elapsed_ms+' ms', 'v'+r.version,
            r.resolved_at && 'Cleared '+new Date(r.resolved_at).toLocaleString()].filter(Boolean).join(' · ')}</div>
          {r.location && <code>{r.location}</code>}
        </div>}
        <button className="btn sm" title="Copy request ID" onClick={async()=>{
          if (await copyTextToClipboard(r.trace_id)) setCopied(r.trace_id)
        }}><Copy size={13}/>{copied===r.trace_id?'Copied':r.trace_id}</button>
      </article>)}
      <div className="filters">
        <button className="btn sm" disabled={!before.length} onClick={()=>setBefore(before.slice(0,-1))}>Newer</button>
        <button className="btn sm" disabled={!page.next} onClick={()=>page.next && setBefore([...before,page.next])}>Older</button>
      </div>
    </>}
    </>}
  </section>
}
