import { useEffect, useMemo, useState } from 'react'
import { CirclePause, GitBranch, Play, RefreshCw, Square } from 'lucide-react'
import { api, req } from '../api'
import { WorkOrderBrief } from './WorkOrderBrief'
import { errorMessage } from '../utils'

/** Production (docs/production-sessions.md): the game's work and native briefs,
 *  plus the director's controls for production sessions. Nothing here starts work by
 *  itself; approving a request lets one named agent key start one session. */

type Reply = { assigned_agent?: string; assigned_key_id?: number | null; id: number; review_id: string; decision: string; comment: string; author: string; created_at: string;
  collected_at: string | null; answers: { answer?: string }[]; round_live?: boolean }
type Order = {
  wo: string; title: string; dept: string; owner: string; milestone: string; git_status: string
  stage: string; category: 'director' | 'internal' | 'queue' | 'done'; next_actor: string; next_step: string
  since: string; worker_state: string; worker_note: string; version: number; source: string
  branch: string; revision: string; findings: string[]
  review: { linked: string; live: { id: string; status: string }[]; rounds: number; stale_link: boolean }
  pending_replies: Reply[]; later_answers: Reply[]
  handoff: { branch: string; revision: string; next_step: string; incomplete_checks: string[]; interruption: string;
    worker_run: { id: number; client: string; state: string; last_progress_at: string } | null; latest_reply: Reply | null }
}
type Request = { id: number; client: string; holder_key_id: number | null; max_workers: number; duration_minutes: number;
  reason: string; requested_by_name: string; created_at: string; scope: string[] }
type Session = { id: number; fence: number; client: string; holder_key_id: number; acquired_at: string; heartbeat_at: string;
  expires_at: string; expired: boolean; grant_id: number; scope: string[]; max_workers: number }
type Snapshot = {
  can_author_orders: boolean
  departments: {id: string; name: string}[]
  status_owner?: 'git' | 'reviewstudio'
  sources: { imported_orders: number; import_commit: string; board_updated_at: string }
  generated_at: string; cursor: number
  authorization: { mode: string; session: Session | null; pending_requests: Request[]
    grants: { id: number; client: string; holder_key_id: number; max_workers: number; expires_at: string; scope: string[] }[]
    last_handoff: { client: string; ended_at: string; reason: string; summary?: string; next_steps?: string[] } | null
    answer_runners: Snapshot['capacity']['runners'] }
  capacity: { runners: { key_id: number; name: string; client: string; mode: string; online: boolean; busy: boolean; quota_until?: number; last_seen: string }[]
    online: number; busy: number; free: number }
  counts: Record<string, number>
  director_queue: { review_id: string; title: string; wo: string; kind: 'decision' | 'preview'; questions: number; since: string }[]
  orders: Order[]
  unlinked_pending_replies: Reply[]
  conflicts: { id: number; wo: string; kind: string; detail: string; created_at: string }[]
}

const STAGE_LABEL: Record<string, string> = {
  awaiting_director: 'Awaiting you', awaiting_producer: 'Awaiting producer', awaiting_check: 'Awaiting a check',
  ready_to_integrate: 'Ready to integrate', running: 'Running', claimed: 'Claimed', in_progress: 'In progress?',
  blocked: 'Blocked', ready: 'Ready', proposed: 'Proposed', done: 'Done', untracked: 'No Git record', unknown: 'Unknown',
}
const recipient = (r: Reply) => r.assigned_key_id ? `${r.assigned_agent || "Agent"} (#${r.assigned_key_id})` : 'No agent assigned'
const when = (t?: string | null) => (t ? new Date(t).toLocaleString() : '—')
const replyText = (r: Reply) =>
  [...(r.answers || []).map((a) => a.answer).filter(Boolean), r.comment].filter(Boolean).join(' · ') || r.decision

export function ProductionView({ project, isDirector, open }: { project: string; isDirector: boolean; open: (id: string) => void }) {
  const [data, setData] = useState<Snapshot>()
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [reload, setReload] = useState(0)
  const [filter, setFilter] = useState('')
  const [showDone, setShowDone] = useState(false)
  const [showQueue, setShowQueue] = useState(false)
  const [brief, showBrief] = useState<string | null>(null)
  const [notice, setNotice] = useState('')
  const url = '/api/projects/' + encodeURIComponent(project) + '/production'

  useEffect(() => {
    let current = true
    const load = () => req<Snapshot>(url + (showDone ? '?include_done=true' : ''))
      .then((d) => { if (current) { setData(d); setError('') } })
      .catch((e) => { if (current) setError(errorMessage(e)) })
    load()
    const timer = window.setInterval(load, 30000)
    return () => { current = false; clearInterval(timer) }
  }, [url, reload, showDone])

  async function run(fn: () => Promise<unknown>) {
    setBusy(true)
    setError('')
    try { await fn() } catch (e) { setError(errorMessage(e)) } finally { setReload((n) => n + 1); setBusy(false) }
  }
  const decide = (r: Request, approve: boolean) => run(() => req(`${url}/requests/${r.id}/decide`,
    { method: 'POST', body: JSON.stringify({ approve }) }))
  const revoke = (grant: number) => run(() => req(`${url}/grants/${grant}/revoke`, { method: 'POST' }))
  const setOwner = (owner: 'git' | 'reviewstudio') => run(() => req(`${url}/status-owner`,
    { method: 'POST', body: JSON.stringify({ status_owner: owner }) }))
  const resolve = (id: number) => run(() => req(`${url}/conflicts/${id}/resolve`, { method: 'POST' }))

  const match = (o: Order) => !filter.trim() || [o.wo, o.title, o.owner, o.next_actor, o.next_step, o.stage, o.branch]
    .join(' ').toLowerCase().includes(filter.trim().toLowerCase())
  const groups = useMemo(() => {
    const rows = (data?.orders || []).filter(match)
    return {
      internal: rows.filter((o) => o.category === 'internal'),
      queue: rows.filter((o) => o.category === 'queue'),
      done: rows.filter((o) => o.category === 'done'),
    }
  }, [data, filter])   // eslint-disable-line react-hooks/exhaustive-deps

  const briefs = data?.orders.filter(o => o.source === 'reviewstudio') ?? []
  const auth = data?.authorization
  const session = auth?.session?.expired ? null : auth?.session
  const automatic = auth?.answer_runners.filter((r) =>
    !r.quota_until && r.online && r.mode === 'automatic' && r.client && r.client !== 'notify') ?? []

  const row = (o: Order) => (
    <article key={o.wo} className="production-row">
      <div className="team-line">
        <strong>{o.wo} · {o.title.replace(/^·\s*/, '')}</strong>
        <span className={'pill ' + (o.category === 'director' ? 'red' : o.stage === 'running' && o.worker_state === 'live' ? 'green' : 'amber')}>
          {o.stage === 'running' && o.worker_state !== 'live' ? 'Running status unconfirmed' : STAGE_LABEL[o.stage] || o.stage}</span>
        {o.dept && <span>{o.dept}</span>}
        {o.source === 'reviewstudio' && <>
          <button className="btn sm" onClick={() => showBrief(o.wo)}>Open brief</button>
          {o.stage === 'ready' && <button className="btn sm" disabled={busy} onClick={() => run(async () => {
            await api.createClaim({ project_slug: project, target_type: 'wo', target_id: o.wo, work_order: o.wo,
              dept: o.dept, branch: o.wo.toLowerCase() })
            setNotice(o.wo + ' checked out.')
          })}>Check out</button>}
        </>}
        {o.git_status && <span className="muted">Git: {o.git_status}</span>}
        {o.review.live.map((r) => (
          <button key={r.id} className="btn sm" onClick={() => open(r.id)}>Review · {r.status.replaceAll('_', ' ')}</button>))}
      </div>
      <div className="team-line"><b>Next: {o.next_actor || '—'}</b><span>{o.next_step}</span>
        {o.since && <span className="muted">since {when(o.since)}</span>}</div>
      {(o.worker_state !== 'none' || o.branch) && (
        <div className="team-line">
          <span className={'pill ' + (o.worker_state === 'live' ? 'green' : o.worker_state === 'none' ? '' : 'amber')}>
            worker {o.worker_state}</span>
          {o.worker_note && <span className="muted">{o.worker_note}</span>}
          {(o.handoff.branch || o.branch) && <code><GitBranch size={12} /> {o.handoff.branch || o.branch}</code>}
          {(o.handoff.revision || o.revision) && <code>{(o.handoff.revision || o.revision).slice(0, 12)}</code>}
        </div>)}
      {o.handoff.incomplete_checks.length > 0 && (
        <div className="team-line"><span>Incomplete checks:</span>{o.handoff.incomplete_checks.map((c) => <code key={c}>{c}</code>)}</div>)}
      {o.pending_replies.map((r) => (
        <p key={r.id}><strong>{recipient(r)}</strong> · Answer {when(r.created_at)} · {r.decision.replaceAll('_', ' ')}{r.collected_at ? '' : ' · not collected'}
          {r.round_live === false ? ' · older round' : ''}: {replyText(r)}</p>))}
      {o.findings.length > 0 && (
        <details><summary>{o.findings.length} producer finding(s)</summary>
          <ul>{o.findings.map((f) => <li key={f}>{f}</li>)}</ul></details>)}
    </article>
  )

  return <section className="team-view production-view">
    <div className="page-title">
      <div><div className="eyebrow">{project} / Production</div><h1>Production</h1></div>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        {briefs.length > 0 && <select aria-label="Open work order brief" className="btn" value=""
          style={{ maxWidth: 'min(265px, 78vw)' }} onChange={e => { if (e.target.value) showBrief(e.target.value) }}>
          <option value="">Work order briefs ({briefs.length})</option>
          {briefs.map(o => <option key={o.wo} value={o.wo}>{o.wo} · {o.title}</option>)}
        </select>}
        {data?.can_author_orders && <button className="btn primary" onClick={() => showBrief('')}>New work order</button>}
        <button className="btn" onClick={() => { setError(''); setReload((n) => n + 1) }}><RefreshCw size={14} /> Refresh</button>
      </div>
    </div>
    {error && <p role="alert" className="team-alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {data && brief !== null && <WorkOrderBrief project={project} wo={brief} departments={data.departments}
      open={open} close={() => showBrief(null)} saved={wo => {
        setNotice(wo + (brief ? ' · Brief updated.' : ' · Created and ready for checkout.'))
        if (!brief) { setShowQueue(true); setFilter('') }
        showBrief(null)
        setReload(n => n + 1)
      }}/>}
    {!data && !error && <p>Loading production…</p>}
    {data && auth && <>
      <section className="panel" style={{ marginBottom: 16 }}>
        <div className="team-line">
          <strong>Imported order status kept by {data.status_owner === 'reviewstudio' ? 'ReviewStudio' : 'Git order files'}</strong>
          <span className="muted">{data.status_owner === 'reviewstudio'
            ? 'Git gets a copy at each checkpoint.'
            : 'New orders created here are managed in ReviewStudio.'}</span>
          {isDirector && (data.status_owner === 'reviewstudio'
            ? <button disabled={busy} className="btn sm" onClick={() => {
                if (confirm('Hand status back to the Git order files? Imports will overwrite status again.')) setOwner('git')
              }}>Return status to Git</button>
            : <button disabled={busy || !data.sources.imported_orders} className="btn sm" onClick={() => {
                if (confirm('Let ReviewStudio keep each order\'s live status? Each order starts from its current Git status. The producer must then stop editing status lines in Git and run board.py --sync-status at checkpoints.')) setOwner('reviewstudio')
              }}>Let ReviewStudio keep status</button>)}
        </div>
      </section>
      <section className="panel" style={{ marginBottom: 16 }}>
        <div className="team-line">
          {session ? <Play size={16} /> : <CirclePause size={16} />}
          <strong>{session ? `Authorized session · ${session.client}` : 'Paused'}</strong>
          <span className="muted">{session ? `until ${when(session.expires_at)}` : 'No active producer session.'}</span>
        </div>
        {session && <div className="team-line">
          <span>Key {session.holder_key_id} · fence {session.fence} · up to {session.max_workers} worker(s)</span>
          <span>Last contact {when(session.heartbeat_at)}</span>
          {session.scope.length > 0 && <span>Scope: {session.scope.join(', ')}</span>}
          {isDirector && <button disabled={busy} className="btn sm" onClick={() => {
            if (confirm('Stop this production session? The producer is told to stop at its next heartbeat.')) revoke(session.grant_id)
          }}><Square size={12} /> Stop</button>}
        </div>}
        <p className="muted">{automatic.length
          ? 'Online listeners set to automatic delivery for replies — ' + automatic.map((r) => r.name || `key ${r.key_id}`).join(', ')
          : 'No automatic reply listener online.'}</p>
        <p className="muted">Listener check-ins show connectivity. Agy reports quota pauses when its CLI provides a reset time.</p>
        {data.capacity.runners.filter(r => r.quota_until).map(r => (
          <p key={r.key_id} className="muted"><strong>{r.name || `Key ${r.key_id}`}</strong> · Quota reached.
            Expected reset {new Date(r.quota_until! * 1000).toLocaleString()}.
            {r.mode === 'manual' && ' Delivery will stay manual.'}</p>))}
        {auth.pending_requests.map((r) => (
          <div key={r.id} className="team-line">
            <span className="pill amber">Request #{r.id}</span>
            <strong>{r.client}</strong>
            <span>{r.max_workers} worker(s) · {r.duration_minutes} min</span>
            <span>{r.scope.length ? r.scope.join(', ') : 'scope: your choice'}</span>
            {r.reason && <span className="muted">{r.reason}</span>}
            <span className="muted">from {r.requested_by_name} · {when(r.created_at)}</span>
            {isDirector && <>
              <button disabled={busy} className="btn primary sm" onClick={() => {
                if (confirm(`Allow ${r.client} to start one session for ${r.duration_minutes} minutes with up to ${r.max_workers} worker(s)?`)) decide(r, true)
              }}>Approve</button>
              <button disabled={busy} className="btn sm" onClick={() => decide(r, false)}>Decline</button>
            </>}
          </div>))}
        {auth.grants.map((g) => (
          <div key={g.id} className="team-line">
            <span className="pill green">Approved #{g.id}</span><span>{g.client} · key {g.holder_key_id}</span>
            <span className="muted">not started · expires {when(g.expires_at)}</span>
            {isDirector && <button disabled={busy} className="btn sm" onClick={() => revoke(g.id)}>Withdraw</button>}
          </div>))}
        {auth.last_handoff && <p className="muted">Last handoff ({auth.last_handoff.client}, {when(auth.last_handoff.ended_at)}):{' '}
          {auth.last_handoff.summary || auth.last_handoff.reason}</p>}
      </section>

      <div className="team-counts">
        {[[data.director_queue.length, 'Awaiting you'], [groups.internal.length, 'Internal follow-ups'],
          [automatic.filter((r) => !r.busy).length, 'Idle automatic listeners'], [data.conflicts.length, 'Conflicts']].map(([n, label]) =>
          <div key={label}><strong>{n}</strong><span>{label}</span></div>)}
      </div>

      <h2>Awaiting you</h2>
      {!data.director_queue.length && <p className="muted">No review rounds are waiting for you.</p>}
      {data.director_queue.map((q) => (
        <div key={q.review_id} className="team-line">
          <span className={'pill ' + (q.kind === 'decision' ? 'red' : '')}>{q.kind === 'decision' ? `${q.questions} question(s)` : 'preview'}</span>
          <button className="btn ghost" onClick={() => open(q.review_id)}>{q.title}</button>
          {q.wo && <span>{q.wo}</span>}
          {q.wo && data.orders.some(o => o.wo === q.wo && o.source === 'reviewstudio') &&
            <button className="btn sm" onClick={() => showBrief(q.wo)}>Open brief</button>}
          <span className="muted">since {when(q.since)}</span>
        </div>))}

      {data.conflicts.length > 0 && <>
        <h2>Conflicts to reconcile</h2>
        {data.conflicts.map((c) => (
          <div key={c.id} className="team-line"><span className="pill red">{c.wo}</span><span>{c.detail}</span>
            <span className="muted">{when(c.created_at)}</span>
            <button disabled={busy} className="btn sm" onClick={() => resolve(c.id)}>Mark reconciled</button></div>))}
      </>}

      <div className="team-line"><h2>Internal follow-ups</h2>
        <input aria-label="Filter production" placeholder="Order, owner, stage or branch" value={filter}
          onChange={(e) => setFilter(e.target.value)} /></div>
      {!groups.internal.length && <p className="muted">{filter.trim() ? 'No internal follow-ups match this filter.' : 'Nothing waiting on the producer, a reviewer or a worker.'}</p>}
      {groups.internal.map(row)}
      {data.unlinked_pending_replies.length > 0 && <>
        <h2>Answers not linked to a work order</h2>
        {data.unlinked_pending_replies.map((r) => (
          <div key={r.id} className="team-line"><button className="btn ghost" onClick={() => open(r.review_id)}>{r.review_id}</button>
            <strong>{recipient(r)}</strong><span>{r.decision.replaceAll('_', ' ')}</span><span className="muted">{replyText(r)}</span></div>))}
      </>}

      <h2>Runners</h2>
      {!data.capacity.runners.length && <p className="muted">No listener has connected. Native clients report through worker runs.</p>}
      {data.capacity.runners.map((r) => (
        <div key={r.key_id} className="team-line"><strong>{r.name || `Key ${r.key_id}`}</strong><span>{r.client || '—'}</span>
          <span className={'pill ' + (r.online ? 'green' : '')}>{r.online ? (r.busy ? 'busy' : 'online') : 'offline'}</span>
          <span>{r.mode}</span><span className="muted">last seen {when(r.last_seen)}</span></div>))}

      <div className="team-line">
        <button className={`btn${showQueue ? ' selected' : ''}`} onClick={() => setShowQueue((v) => !v)}>
          {showQueue ? 'Hide' : 'Show'} ready and proposed ({groups.queue.length})</button>
        <button className={`btn${showDone ? ' selected' : ''}`} onClick={() => setShowDone((v) => !v)}>
          {showDone ? 'Hide' : 'Show'} done</button>
      </div>
      {showQueue && groups.queue.map(row)}
      {showDone && groups.done.map(row)}
      <p className="muted">Snapshot {when(data.generated_at)} · event cursor {data.cursor}</p>
    </>}
  </section>
}
