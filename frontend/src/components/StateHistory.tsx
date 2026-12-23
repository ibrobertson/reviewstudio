import { useEffect, useState } from 'react'
import { ArrowRight, Clock3, RefreshCw, Search } from 'lucide-react'
import { req } from '../api'
import { errorMessage } from '../utils'
import type { AdminProjectRecord } from '../types'

type RecordKey = { stream: string; entity: string; wo?: string }
type Entry = RecordKey & {
  seq: number; recorded_at: string; previous: string | null; value: string | null; action: string
  version: number | null; trace_id: string | null; user_id: number | null; key_id: number | null
}
type History = { items: Entry[]; next: number | null; streams: string[]; issues: (RecordKey & {code: string})[] }
const titles: Record<string,string> = {
  roadmap_revisions: 'Milestones and features', studio_decisions: 'Owner decisions',
  roadmap_feature_orders: 'Work order links', roadmap_priorities: 'Current milestone',
  production_orders: 'Work orders', production_session_requests: 'Session requests', claims: 'Checkouts',
  roadmap_dependencies: 'Dependencies', production_worker_runs: 'Worker runs',
}
function title(stream: string) {
  return titles[stream] || stream.replaceAll('_',' ').replace(/^./,c=>c.toUpperCase())
}
function value(raw: string | null) {
  return raw === null ? 'Removed' : raw === '' ? 'Git managed' : raw.replaceAll('_',' ')
}

export function StateHistory({projects, initial, trace}: {
  projects: AdminProjectRecord[]; initial: string; trace:(project:string,id:string)=>void
}) {
  const [project, game] = useState(initial || projects[0]?.slug || '')
  const [stream, category] = useState('')
  const [search, draft] = useState('')
  const [q, query] = useState('')
  const [baseline, inventory] = useState(false)
  const [before, page] = useState<number[]>([])
  const [data, show] = useState<History>()
  const [error, fail] = useState('')
  useEffect(()=>{
    if (!project) return
    const abort = new AbortController()
    const params = new URLSearchParams({project,stream,q,baseline:String(baseline),before:String(before.at(-1)||0)})
    fail('')
    req<History>('/api/admin/state-history?'+params,{signal:abort.signal}).then(next=>{
      if (!abort.signal.aborted) show(next)
    }).catch(e=>{if (!abort.signal.aborted) fail(errorMessage(e))})
    return ()=>abort.abort()
  },[project,stream,q,baseline,before])
  function filter(text: string) {
    query(text); draft(text); page([])
  }
  if (!projects.length) return <p>No games available.</p>
  return <>
    <form className="filters" onSubmit={e=>{e.preventDefault();filter(search)}}>
      <select aria-label="Game history" value={project} onChange={e=>{game(e.target.value); show(undefined); filter('')}}>
        {projects.map(p=><option key={p.slug} value={p.slug}>{p.name}</option>)}
      </select>
      <select aria-label="Record type" value={stream} onChange={e=>{category(e.target.value);page([])}}>
        <option value="">All record types</option>
        {data?.streams.map(s=><option key={s} value={s}>{title(s)}</option>)}
      </select>
      <input type="search" aria-label="Search history" placeholder="WO, milestone, feature, state or request ID"
        maxLength={128} value={search} onChange={e=>draft(e.target.value)}/>
      <button className="btn sm"><Search size={14}/>Search</button>
      <button type="button" className="btn sm" onClick={()=>page([])}><RefreshCw size={14}/>Latest</button>
    </form>
    <label className="state-inventory"><input type="checkbox" checked={baseline}
      onChange={e=>{inventory(e.target.checked);page([])}}/> Include records present at installation</label>
    {error ? <p role="alert">{error}</p> : !data ? <p>Loading history…</p> : <>
      <div className="state-issues">
        <strong>Game checks · {data.issues.length} open</strong>
        {data.issues.map((issue,i)=><button className="btn sm" key={i} onClick={()=>{
          category(''); inventory(true); filter(issue.wo || issue.entity)
        }}>{issue.wo || issue.entity} · {issue.code}</button>)}
      </div>
      <p className="muted">Stored changes in commit order, newest first. A card combines these records to show current progress.
        Installation entries show the first observed state.</p>
      {!data.items.length && <p>No matching changes.</p>}
      {data.items.map(r=><article className="log-row" key={r.seq}>
        <div><strong>{title(r.stream)}</strong><div className="muted">#{r.seq} · {new Date(r.recorded_at).toLocaleString()}</div></div>
        <div><strong>{r.entity}</strong> {r.wo && !r.entity.includes(r.wo) && ' · '+r.wo}
          <div className="state-transition">
            {r.action==='baseline' ? <small>At installation</small> : r.previous!==null ?
              <>{value(r.previous)}<ArrowRight size={14}/></> : <small>Created</small>}
            <b>{value(r.value)}</b>
          </div>
          <div className="muted">{[r.version!==null && 'Version '+r.version,r.user_id && 'User '+r.user_id,
            r.key_id && 'Key '+r.key_id].filter(Boolean).join(' · ')}</div>
        </div>
        {r.trace_id && <button type="button" className="btn sm" onClick={()=>trace(project,r.trace_id!)}>
          <Clock3 size={13}/>Trace request</button>}
      </article>)}
      <div className="filters">
        <button className="btn sm" disabled={!before.length} onClick={()=>page(before.slice(0,-1))}>Newer</button>
        <button className="btn sm" disabled={!data.next} onClick={()=>data.next && page([...before,data.next])}>Older</button>
      </div>
    </>}
  </>
}
