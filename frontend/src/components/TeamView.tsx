import { useEffect, useState } from 'react'
import { GitBranch, GitMerge, Globe, RefreshCw, Users } from 'lucide-react'
import { api, ApiError, req } from '../api'
import type { ClaimItem } from '../types'
import { errorMessage } from '../utils'
import { TeamGuide } from './TeamGuide'

type DeliveryFailure = {
  id: number
  state: string
  error_summary?: string
  error_detail?: string
  updated: number
}

type Row = ClaimItem & {
  review_id: string; review_status: string; title: string; responder: string
  can_manage: boolean; commit_sha: string; ticket_author?: string; recoverable: boolean
  latest_failure?: DeliveryFailure | null
}
type Team = {
  claims: Row[]
  teams: Record<string, {user_id:number; key_id:number|null; label:string}[]>
  queue: {claim_id:number; review_id:string; commit_sha:string; title:string; answered_by_name:string}[]
  lock: {claim_id:number; started_at:string}|null
  can_unlock: boolean
  available: {target_id:string; target_type:'wo'|'ticket'|'review'; author_name?:string; title:string; dept:string}[]
}

export function TeamView({project, refresh, open}: {project:string; refresh:number; open:(id:string)=>void}) {
  const [data, setData] = useState<Team>()
  const [loadError, setLoadError] = useState('')
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const [reload, setReload] = useState(0)
  const [filter, setFilter] = useState('')
  const [handoff, setHandoff] = useState(0)
  const [recipient, setRecipient] = useState('')
  const [showGuide, setShowGuide] = useState(false)
  const url = '/api/projects/' + encodeURIComponent(project)
  useEffect(() => {
    let latest = 0
    const load = async () => {
      const request = ++latest
      try {
        const next = await req<Team>(url+'/team')
        if (request !== latest) return
        setData(next)
        setLoadError('')
      } catch (e) {
        if (request !== latest) return
        const detail = e instanceof ApiError && e.status >= 500
          ? `Server returned ${e.status}.` : errorMessage(e, '')
        setLoadError(`Couldn’t refresh Team activity. ${detail} Retrying automatically.`)
      }
    }
    load()
    const timer = window.setInterval(load, 30000)
    return () => { latest++; clearInterval(timer) }
  }, [url, refresh, reload])
  async function run(fn:()=>Promise<unknown>) {
    setBusy(true)
    setActionError('')
    try { await fn(); setHandoff(0); setRecipient('') }
    catch (e) { setActionError(errorMessage(e)) }
    finally { setReload(n=>n+1); setBusy(false) }
  }
  const match = (text:string) => text.toLowerCase().includes(filter.trim().toLowerCase())
  const active = data?.claims.filter(c=>c.is_active) || []
  const expiring = active.filter(c=>c.state==='active' && c.remaining_seconds<3600)
  const lock = data?.lock
  return <section className="team-view">
    <div className="page-title">
      <div><div className="eyebrow">{project} / Collaboration</div><h1>Team activity</h1></div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button className={`btn${showGuide ? ' selected' : ''}`} onClick={() => setShowGuide(v => !v)}><Globe size={14}/> {showGuide ? 'Hide setup guide' : 'Multi-machine guide'}</button>
        <button className="btn" onClick={()=>{ setActionError(''); setReload(n=>n+1) }}><RefreshCw size={14}/> Refresh</button>
      </div>
    </div>
    {showGuide && (
      <section className="panel agent-setup" style={{ marginBottom: 16 }}>
        <TeamGuide game={project} origin={window.location.origin} heading="Collaborating across machines" />
      </section>
    )}
    {loadError && <p role="alert" className="team-alert">{loadError}</p>}
    {actionError && <p role="alert" className="team-alert">{actionError}</p>}
    {!data && !loadError && <p>Loading checkouts…</p>}
    {data && <>
      <div className="team-counts">
        {[[active.length,'Open checkouts'],[data.available.length,'Available tasks'],[expiring.length,'Expire within 1h'],[data.queue.length,'Ready to merge']].map(([n,label])=>
          <div key={label}><strong>{n}</strong><span>{label}</span></div>)}
      </div>
      {lock && <div className="team-alert">Integrating #{lock.claim_id} since {new Date(lock.started_at).toLocaleString()} {' '}
        {data.can_unlock && <button disabled={busy} className="btn sm" onClick={()=>{
          if (confirm('Confirm that the previous producer has stopped. Unlock this integration for retry?')) run(()=>req(url+'/unlock/'+lock.claim_id,{method:'POST'}))
        }}>Recover interrupted merge</button>}</div>}
      <h2><GitMerge size={17}/> Merge queue</h2>
      {data.queue.length===0 && <p className="muted">Approved reviews with a branch and commit appear here.</p>}
      {data.queue.map((q,i)=><div className="team-line" key={q.claim_id}><span className="pill">{i+1}</span>
        <button className="btn ghost" onClick={()=>open(q.review_id)}>{q.title}</button>
        <code>{q.commit_sha.slice(0,12)}</code><span>Approved by {q.answered_by_name}</span></div>)}
      <div className="team-line"><h2><Users size={17}/> Checkouts</h2>
        <input aria-label="Filter team activity" placeholder="Person, agent, task or path" value={filter} onChange={e=>setFilter(e.target.value)}/></div>
      {!active.length && <p className="muted">No open checkouts.</p>}
      {active.filter(c=>match([c.title,c.work_order,c.target_id,c.agent_name,c.claimed_by_name,c.branch,...c.paths].join(' '))).map(c=>{
        const people=data.teams[c.dept] || []
        const person=people.find(p=>p.user_id+':'+p.key_id===recipient)
        const locked=lock?.claim_id===c.id
        const waiting=c.state==='in_review'
        return <article key={c.id}>
          <div className="team-line"><strong>#{c.id} · {c.title || c.work_order || c.target_id}</strong>
            <span className={'pill '+(waiting?'green':c.remaining_seconds<3600?'red':'amber')}>
              {waiting?'In review':Math.ceil(c.remaining_seconds/60)+' min left'}</span>
            <span>{c.dept}</span>
            {(c.review_id || c.target_type==='review') && <button className="btn sm" onClick={()=>open(c.review_id || c.target_id)}>Open review</button>}
          </div>
          <div className="team-line"><b>{c.claimed_by_name}</b>{c.agent_name || 'Human checkout'}
            {c.branch && <code><GitBranch size={12}/> {c.branch}</code>}
            <span>Last update {new Date(c.heartbeat_at).toLocaleString()}</span>
          </div>
          {c.ticket_author && <p>Submitted by {c.ticket_author}</p>}
          {c.note && <p>{c.note}</p>}
          <div className="team-line">{c.paths.length ? c.paths.map(p=><code key={p}>{p}</code>) : 'No paths reserved'}</div>
          {c.latest_failure && (
            <div className="delivery-error">
              <div><strong>Last listener run failed:</strong> {c.latest_failure.error_summary || 'Inspect the listener worktree before retrying.'}</div>
              {c.latest_failure.error_detail && c.latest_failure.error_detail !== c.latest_failure.error_summary && (
                <details>
                  <summary>Listener error log</summary>
                  <pre>{c.latest_failure.error_detail}</pre>
                </details>
              )}
            </div>
          )}
          {c.responder && <p>{c.review_status.replaceAll('_',' ')} · {c.responder}</p>}
          {c.can_manage && !locked && <div className="team-line">
            <button disabled={busy} className="btn sm" onClick={()=>{setHandoff(handoff===c.id?0:c.id);setRecipient('')}}>Hand off</button>
            <button disabled={busy} className="btn sm" onClick={()=>{if(confirm('Release checkout #'+c.id+' and its paths?')) run(()=>api.releaseClaim(c.id))}}>Release</button>
            {handoff===c.id && <><select aria-label="Assign to" value={recipient} onChange={e=>setRecipient(e.target.value)}>
              <option value="">Choose a person or agent</option>
              {people.map(p=><option key={p.user_id+':'+p.key_id} value={p.user_id+':'+p.key_id}>{p.label}</option>)}</select>
              <button disabled={!person||busy} className="btn primary sm" onClick={()=>person && run(()=>api.reassignClaim(c.id,person.user_id,'',person.key_id))}>Transfer</button></>}
          </div>}
        </article>
      })}
      <h2>Available work</h2>
      {!data.available.length && <p className="muted">No unassigned tasks.</p>}
      {data.available.filter(t=>match(t.title+' '+t.dept+' '+t.target_id)).map(t=><div className="team-line" key={t.target_type+t.target_id}>
        <span className="pill">{t.dept}</span><strong>{t.title}</strong><span>{t.target_type}</span>{t.author_name && <span>Submitted by {t.author_name}</span>}
        <button className="btn sm" disabled={busy} onClick={()=>run(()=>api.createClaim({project_slug:project,target_type:t.target_type,target_id:t.target_id,dept:t.dept}))}>Check out</button>
      </div>)}
      <h2>Recent activity</h2>
      {data.claims.filter(c=>!c.is_active && match([c.claimed_by_name,c.agent_name,c.work_order,c.target_id,c.state].join(' '))).slice(0,30).map(c=>
        <div key={c.id} className="team-line"><span className="pill">{c.state}</span>
          <strong>#{c.id} · {c.work_order || c.target_id}</strong> {c.claimed_by_name} {c.agent_name}
          {c.closed_at && <span>{new Date(c.closed_at).toLocaleString()}</span>}
          {c.recoverable && <button disabled={busy} className="btn sm" onClick={()=>run(()=>req('/api/claims/'+c.id+'/recover',{method:'POST'}))}>Recover checkout</button>}
        </div>)}
    </>}
  </section>
}
