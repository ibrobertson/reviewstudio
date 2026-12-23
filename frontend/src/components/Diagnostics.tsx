import { useEffect, useState } from 'react'
import { Copy, RefreshCw, Search } from 'lucide-react'
import { req } from '../api'
import { copyTextToClipboard, errorMessage } from '../utils'
import type { AdminProjectRecord } from '../types'
import { StateHistory } from './StateHistory'
import './diagnostics.css'

type Entry = {
  id: number; created_at: string; level: string; trace_id: string; operation: string; source: string
  code: string; project: string; elapsed_ms: number | null; status: number | null; version: string
  wo: string; claim_id: number | null; user_id: number | null; key_id: number | null; location: string
  resolved_at: string | null
}
type Page = {items: Entry[]; next: number | null; days: number; max_rows: number}

export function Diagnostics({projects}: {projects: AdminProjectRecord[]}) {
  const [history, showHistory] = useState(false)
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
    const controller = new AbortController()
    const params = new URLSearchParams({project, level, source, q, before: String(before.at(-1) || 0)})
    setError('')
    setPage(undefined)
    req<Page>('/api/admin/logs?' + params, {signal:controller.signal}).then(setPage).catch(e => {
      if (!controller.signal.aborted) setError(errorMessage(e))
    })
    return () => controller.abort()
  }, [project, level, source, q, before])

  return <section className="logs">
    <div className="log-tabs">
      <button className="btn sm" aria-pressed={!history} onClick={()=>showHistory(false)}>Diagnostic log</button>
      <button className="btn sm" aria-pressed={history} onClick={()=>showHistory(true)}>State history</button>
    </div>
    {history ? <StateHistory projects={projects} initial={project} trace={(game,id)=>{
      setProject(game); setLevel(''); setSource(''); setSearch(id); setQ(id); setBefore([]); showHistory(false)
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
        {['http','mcp','browser','checkout','order','background'].map(s=><option key={s} value={s}>{s.toUpperCase()}</option>)}
      </select>
      <input type="search" aria-label="Search diagnostics" placeholder="Request ID, code, tool, #checkout, WO or key:7"
        value={search} onChange={e=>setSearch(e.target.value)} maxLength={128}/>
      <button className="btn sm" type="submit"><Search size={14}/>Search</button>
      <button className="btn sm" type="button" onClick={()=>setBefore([])}><RefreshCw size={14}/>Latest</button>
    </form>
    {error ? <p role="alert">{error}</p> : !page ? <p>Loading events…</p> : <>
      <p className="muted">Newest first · Local time · Up to {page.days} days or {page.max_rows.toLocaleString()} events</p>
      {!page.items.length && <p>No matching events.</p>}
      {page.items.map(r=><article className="log-row" key={r.id}>
        <div><span className={'log-level '+r.level}>{r.level}</span> {r.source} · {new Date(r.created_at).toLocaleString()}</div>
        <div><strong>{r.code || r.status}</strong> {r.operation}
          <div className="muted">{[r.project, r.wo, r.claim_id && 'Checkout #'+r.claim_id,
            r.user_id && 'User '+r.user_id, r.key_id && 'Key '+r.key_id, r.code && r.status && 'Status '+r.status,
            r.elapsed_ms != null && r.elapsed_ms+' ms', 'v'+r.version,
            r.resolved_at && 'Cleared '+new Date(r.resolved_at).toLocaleString()].filter(Boolean).join(' · ')}</div>
          {r.location && <code>{r.location}</code>}
        </div>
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
