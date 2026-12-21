import { useEffect, useState } from 'react'
import { ChevronsDownUp, ChevronsUpDown, Globe, RefreshCw, Users } from 'lucide-react'
import { api, ApiError, req } from '../api'
import { CheckoutCard, checkoutStatuses, type Checkout, type CheckoutStatus, type Recipient } from './CheckoutCard'
import { errorMessage } from '../utils'
import { TeamGuide } from './TeamGuide'

type Team = {
  claims: Checkout[]
  teams: Record<string, Recipient[]>
  lock: {claim_id:number; started_at:string}|null
  can_unlock: boolean
  available: {target_id:string; target_type:'wo'|'ticket'|'review'; author_name?:string; title:string; dept:string}[]
}

export function TeamView({project, refresh, open, deptName}: {deptName:(id:string)=>string; project:string; refresh:number; open:(id:string)=>void}) {
  const [data, setData] = useState<Team>()
  const [loadError, setLoadError] = useState('')
  const [actionError, setActionError] = useState('')
  const [busy, setBusy] = useState(false)
  const [reload, setReload] = useState(0)
  const [filter, setFilter] = useState('')
  const [category, setCategory] = useState<CheckoutStatus | 'open'>('open')
  const [expanded, setExpanded] = useState<Set<number>>()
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
        const first = next.claims.find(c=>c.is_active)
        if (first) setExpanded(prev=>prev ?? new Set([first.id]))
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
    try { await fn() }
    catch (e) { setActionError(errorMessage(e)) }
    finally { setReload(n=>n+1); setBusy(false) }
  }
  const match = (text:string) => text.toLowerCase().includes(filter.trim().toLowerCase())
  const active = data?.claims.filter(c=>c.is_active) || []
  const department = (c: Checkout) => deptName(c.display_dept || c.dept) || 'Unassigned'
  const categories = Object.keys(checkoutStatuses) as CheckoutStatus[]
  const counts = {open: active.length, awaiting_review: 0, changes_requested: 0, approved: 0, merge_queue: 0, merged: 0}
  for (const c of data?.claims || []) {
    if (c.checkout_status) counts[c.checkout_status]++
  }
  const selected = category === 'open' ? active : data?.claims.filter(c=>c.checkout_status === category) || []
  const shown = selected.filter(c=>match([c.title,c.work_order,c.target_id,c.agent_name,c.agent_key_name,
    c.claimed_by_name,department(c),c.round_label,c.branch,c.merged_commit,c.commit_sha,...c.paths].join(' ')))
  if (category === 'merge_queue') shown.sort((a,b)=>(a.queue_position || 0) - (b.queue_position || 0))
  function changeCards(cards: Checkout[], show: boolean) {
    setExpanded(prev=>{
      const next = new Set(prev)
      for (const c of cards) {
        if (show) next.add(c.id)
        else next.delete(c.id)
      }
      return next
    })
  }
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
      <div className="team-line checkout-tools">
        <h2><Users size={17}/> Checkout Status</h2>
        {expiring.length > 0 && <span className="co-warning">{expiring.length} expiring within 1h</span>}
        <input aria-label="Filter team activity" placeholder="Person, agent, task or path" value={filter} onChange={e=>setFilter(e.target.value)}/>
        <div>
          <button className="btn" disabled={shown.every(c=>expanded?.has(c.id))} onClick={()=>changeCards(shown,true)}>
            <ChevronsUpDown size={15}/>Expand all</button>
          <button className="btn" disabled={!shown.some(c=>expanded?.has(c.id))} onClick={()=>changeCards(shown,false)}>
            <ChevronsDownUp size={15}/>Collapse all</button>
        </div>
      </div>
      <div className="checkout-filters" role="group" aria-label="Filter checkouts by status">
        <button aria-pressed={category === 'open'} onClick={()=>setCategory('open')}>All open <b>{counts.open}</b></button>
        {categories.map(key=><button key={key} aria-pressed={category === key} onClick={()=>setCategory(key)}>
          {checkoutStatuses[key].label} <b>{counts[key]}</b>
        </button>)}
      </div>
      {lock && <div className="team-alert">
        Merge Queue · Checkout #{lock.claim_id} locked since {new Date(lock.started_at).toLocaleString()} {' '}
        {data.can_unlock && <button disabled={busy} className="btn sm" onClick={()=>{
          if (confirm('Confirm that the previous producer has stopped. Unlock this integration for retry?')) run(()=>req(url+'/unlock/'+lock.claim_id,{method:'POST'}))
        }}>Recover interrupted merge</button>}
      </div>}
      {!shown.length && <p className="muted">{filter.trim() ? 'No matching checkouts.' :
        category === 'open' ? 'No open checkouts.' : category === 'merged' ? 'No confirmed merges yet.' :
        'No checkouts in this category.'}</p>}
      <div className="checkout-list">
        {shown.map(c=><CheckoutCard key={c.id} c={c} expanded={!!expanded?.has(c.id)}
          toggle={()=>changeCards([c],!expanded?.has(c.id))} department={department(c)}
          locked={lock?.claim_id===c.id} people={data.teams[c.dept] || []} busy={busy} run={run} open={open}/>)}
      </div>
      <h2>Available work ({data.available.length})</h2>
      {!data.available.length && <p className="muted">No unassigned tasks.</p>}
      {data.available.filter(t=>match(t.title+' '+t.dept+' '+t.target_id)).map(t=><div className="team-line" key={t.target_type+t.target_id}>
        <span className="pill">{t.dept}</span><strong>{t.title}</strong><span>{t.target_type}</span>{t.author_name && <span>Submitted by {t.author_name}</span>}
        <button className="btn sm" disabled={busy} onClick={()=>run(()=>api.createClaim({project_slug:project,target_type:t.target_type,target_id:t.target_id,dept:t.dept}))}>Check out</button>
      </div>)}
      <h2>Recent activity</h2>
      {data.claims.filter(c=>!c.is_active && match([c.claimed_by_name,c.agent_name,c.work_order,c.target_id,c.state].join(' '))).slice(0,30).map(c=>
        <div key={c.id} className="team-line"><span className="pill">{c.checkout_status === 'merged' ? checkoutStatuses.merged.label : c.state}</span>
          <strong>#{c.id} · {c.work_order || c.target_id}</strong> {c.claimed_by_name} {c.agent_name}
          {c.closed_at && <span>{new Date(c.closed_at).toLocaleString()}</span>}
          {c.recoverable && <button disabled={busy} className="btn sm" onClick={()=>run(()=>req('/api/claims/'+c.id+'/recover',{method:'POST'}))}>Recover checkout</button>}
        </div>)}
    </>}
  </section>
}
