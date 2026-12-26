import { recipientLabel } from './feedback'
import { OrderLink } from './OrderLink'
import type { Shortcut } from './Overview'
import { WorkOrderCard } from './WorkOrderCard'
import { DepartmentRequests } from './DepartmentRequests'
import { DepartmentResults } from './DepartmentResults'
import { RelatedDocuments } from './DocumentLibrary'
import { useEffect, useMemo, useState } from 'react'
import type { ReviewSummary } from '../types'
import { historyByOrder } from './reviewGroups'
import {
  ArrowRight,
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  ChevronsUpDown,
  CirclePause,
  Filter,
  FolderGit2,
  GitFork,
  History,
  Layers,
  Map,
  MessagesSquare,
  Network,
  Play,
  RefreshCw,
  Search,
  Square,
  X,
} from 'lucide-react'
import { api, formatStatusLabel, req, statusPillClass } from '../api'
import { errorMessage } from '../utils'
import { OrderLinks } from './OrderLinks'
import { WorkOrderBrief } from './WorkOrderBrief'
import { agentLabel, producerLabel } from './CheckoutCard'
import {
  Ownership,
  stamp as when,
  stages,
  status,
  toggle,
  targetKey,
  type Focus,
  type Index,
  type Order,
  type Request,
  type Session,
  type Snapshot,
  type Target,
} from './planning'

type Reply = Order['pending_replies'][number]
const recipient = (r: Reply) => recipientLabel(r, r.assigned_agent)
const replyText = (r: Reply) =>
  [...(r.answers || []).map((a) => a.answer).filter(Boolean), r.comment].filter(Boolean).join(' · ') || r.decision

const phases = {
  starting: 'Starting', working: 'Working', waiting: 'Waiting for feedback', idle: 'No eligible work',
  recovering: 'Recovering', blocked: 'Needs attention', quota: 'Compute paused', disconnected: 'Contact lost',
}

function SavedWork({ status, expanded }: { status: NonNullable<Session['recovery']>; expanded: boolean }) {
  const locations = Object.entries(status.locations)
  if (!locations.length) return null
  return (
    <details open={expanded}>
      <summary>Saved work · {when(status.updated_at)}</summary>
      {locations.map(([wo, loc]) => (
        <div key={wo}>
          <OrderLink wo={wo} /> · {loc.branch || 'Detached'} · <code>{loc.revision.slice(0, 10)}</code>
          {loc.dirty && <strong> · Local edits</strong>}
          <div><code>{loc.worktree}</code></div>
        </div>
      ))}
    </details>
  )
}

function RecoveryPanel({ session }: { session: Session }) {
  const [now, setTime] = useState(Date.now)
  useEffect(() => {
    const timer = window.setInterval(() => setTime(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [])
  const status = session.recovery!
  const remaining = Math.max(0, Math.ceil((Date.parse(session.expires_at) - now) / 60000))
  const delay = status.retry_at && Math.ceil((Date.parse(status.retry_at) - now) / 1000)
  const held = status.phase === 'blocked' || status.phase === 'disconnected'
  return (
    <section className="producer-recovery" data-held={held} aria-label="Producer status">
      <div className="team-line">
        <strong>{session.client} · {status.computer}</strong>
        <span className="pill">{remaining ? phases[status.phase] : 'Approval expired'}</span>
        <span className="muted">{remaining} min left · {session.scope.join(', ') || 'Whole game'}</span>
      </div>
      {remaining > 0 && <p role={held ? 'alert' : 'status'}>{status.reason}</p>}
      {remaining > 0 && typeof delay === 'number' && (
        <p>{delay > 0 ? `Retry in ${delay}s` : 'Checking retry status'} · Attempt {status.attempt}</p>
      )}
      {status.last_result && <p>Last result · {status.last_result} · {when(status.last_result_at)}</p>}
      <SavedWork status={status} expanded={held} />
    </section>
  )
}

type RecoveryItem = NonNullable<Snapshot['idle_pool']>['items'][number]

function RecoveryBadge({ item }: { item: RecoveryItem }) {
  return (
    <span className="recovery-badge">
      <span className={'pill ' + (item.state === 'returned' ? 'green' : 'amber')}>
        {{ returned: 'In shared pool', held: 'Recovery needed', warning: 'Save a checkpoint', return_due: 'Return pending' }[item.state]}
      </span>
      {item.alert && <span>{item.alert}</span>}
      {item.state === 'warning' && item.deadline && <span>Check due {when(item.deadline)}</span>}
    </span>
  )
}

function RecoveryDetails({ item }: { item: RecoveryItem }) {
  return (
    <div className="recovery-details">
      <RecoveryBadge item={item} />
      <div>{item.reason}</div>
      <div>{item.machine || 'Host unknown'} · <code>{item.worktree || 'Worktree not reported'}</code></div>
      <div>Branch <code>{item.branch || 'not recorded'}</code> · Last revision <code>{item.revision || 'unknown'}</code></div>
      <div className="muted">
        {item.verified_revision ? <>Remote matched <code>{item.verified_revision}</code>{item.verified_at && <> at {when(item.verified_at)}</>}</> : 'Remote copy unverified'}
        {item.dirty ? ' · Local edits reported' : ''}
        {item.recorded_at && <> · Inspected {when(item.recorded_at)}</>}
      </div>
    </div>
  )
}

type Props = {
  reviews: ReviewSummary[]
  shortcut?: Shortcut
  clearShortcut: () => void
  project: string
  isDirector: boolean
  onDecision: () => void
  open: (id: string) => void
  index: Index
  reload: () => void
  focus?: Focus
  clearFocus: () => void
  goRoadmap: (t?: Target) => void
}

function nextStep(o: Order) {
  const study = o.review.live.find(r => r.is_study)
  if (study && o.pending_replies.some(f => f.review_id === study.id)) {
    return study.status === 'pow_wow' ? 'Discuss the study with the director' : 'Study answered · Record the feedback'
  }
  if (study?.status === 'needs_review') return 'Waiting for a creative choice'
  if (o.card.status === 'awaiting_review') return 'Waiting for the director’s review'
  if (o.card.status === 'merge_queue') return 'Waiting for verification on the main branch'
  if (o.card.status === 'ready') return 'Ready for assignment'
  if (o.stage === 'claimed' && o.claims.length) return o.worker_note ? 'Worker activity unconfirmed' : ''
  let text = o.next_step?.replace(/^Blocked:\s*/i, '') || ''
  for (const review of o.review.live) {
    text = text.replaceAll(review.id, review.round_label || 'the current round')
  }
  return text
}

function OrderRefs({ text }: { text: string }) {
  return <>{text.split(/(\bWO-\d+\b)/gi).map((part, i) => i % 2 ? <OrderLink key={i} wo={part} /> : part)}</>
}

export function ProductionView({ reviews: library, shortcut, clearShortcut, project, isDirector, onDecision, open, index, reload, focus, clearFocus, goRoadmap }: Props) {
  const { plan, orders, byId, dept, children, parents, roots, edges, family } = index
  const history = useMemo(() => historyByOrder(library, project), [library, project])
  const data = plan.production
  const [desk, setDesk] = useState<Order | 'all' | null>(null)
  const requests = data?.department_requests || []
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [brief, showBrief] = useState<string | null>(null)
  const [notice, setNotice] = useState('')
  const [tab, setTab] = useState('Follow-ups')
  const [search, query] = useState('')
  const [department, choose] = useState('')
  const [stage, setStage] = useState('')
  const [expanded, expand] = useState(new Set<string>())
  const [folded, fold] = useState(new Set<string>())
  const [pending, setPending] = useState(false)
  const [controls, setControls] = useState(false)
  const [saved, setSaved] = useState<{
    tab: string
    search: string
    department: string
    stage: string
    expanded: Set<string>
    folded: Set<string>
  }>()
  const url = '/api/projects/' + encodeURIComponent(project) + '/production'

  function reset(name: string) {
    setTab(name)
    query('')
    choose('')
    setStage('')
    expand(new Set())
    fold(new Set())
  }
  useEffect(() => {
    if (!shortcut) return
    select(shortcut === 'dependencies' ? 'Dependencies' : shortcut === 'session' ? 'Follow-ups' : 'All orders')
    if (shortcut === 'open') setStage('open')
    setControls(shortcut === 'session')
  }, [shortcut])
  useEffect(() => {
    if (!focus) {
      if (saved && !shortcut) restore()
      return
    }
    setSaved((prev) => prev || { tab, search, department, stage, expanded, folded })
    setControls(false)
    setPending(false)
    reset(focus.tree ? 'Dependencies' : 'All orders')
    if (focus.wo && !focus.tree) expand(new Set([focus.wo]))
  }, [focus])
  function select(name: string) {
    clearFocus()
    setSaved(undefined)
    reset(name)
  }
  function restore() {
    if (!saved) return
    setTab(saved.tab)
    query(saved.search)
    choose(saved.department)
    setStage(saved.stage)
    expand(saved.expanded)
    fold(saved.folded)
    setSaved(undefined)
    clearFocus()
  }
  useEffect(() => {
    if (!notice) return
    const timer = window.setTimeout(() => setNotice(''), 6000)
    return () => window.clearTimeout(timer)
  }, [notice])
  async function run(fn: () => Promise<unknown>) {
    setBusy(true)
    setNotice('')
    setError('')
    try {
      await fn()
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      reload()
      setBusy(false)
    }
  }
  const decide = (r: Request, approve: boolean) =>
    run(async () => {
      try {
        await req(`${url}/requests/${r.id}/decide`, { method: 'POST', body: JSON.stringify({ approve }) })
        setNotice(`Request #${r.id} ${approve ? 'approved' : 'declined'}.`)
      } finally {
        onDecision()
      }
    })
  const revoke = (grant: number) => run(() => req(`${url}/grants/${grant}/revoke`, { method: 'POST' }))
  const setOwner = (owner: 'git' | 'reviewstudio') =>
    run(() => req(`${url}/status-owner`, { method: 'POST', body: JSON.stringify({ status_owner: owner }) }))
  const resolve = (id: number) => run(() => req(`${url}/conflicts/${id}/resolve`, { method: 'POST' }))
  const briefs = data?.orders.filter((o) => o.source === 'reviewstudio') ?? []
  const pool = data?.idle_pool
  const auth = data?.authorization
  const session = auth?.session?.expired ? null : auth?.session
  const automatic =
    auth?.answer_runners.filter(
      (r) => !r.quota_until && r.online && (r.effective_mode ?? r.mode) === 'automatic' && r.client && r.client !== 'notify',
    ) ?? []

  const tracked = orders.filter((o) => o.stage !== 'untracked')
  const groups: [string, Order[]][] = [
    ['Follow-ups', tracked.filter((o) => o.category === 'director' || o.category === 'internal' || o.card.status === 'blocked' || o.card.status === 'stuck')],
    ['Dependencies', tracked.filter((o) => children.has(o.wo) || parents.has(o.wo))],
    ['Ready', tracked.filter((o) => o.card.status === 'ready')],
    ['Proposed', tracked.filter((o) => o.card.status === 'proposed')],
    ['Done', tracked.filter((o) => o.stage === 'done')],
    ['All orders', tracked],
  ]
  const single = Boolean(focus?.wo && !focus.tree)
  // A focused order already has its own card. Keep its recovery info there.
  const resume = (pool?.items ?? []).filter(item => !single || (item.wo === focus?.wo && !byId.has(item.wo)))
  const tree = tab === 'Dependencies' && !single
  const scope = focus && new Set(focus.feature && !focus.wo ? index.links(focus.feature).filter(l => l.state === 'confirmed').map(l => l.wo) : [focus.wo])
  const reference = focus?.wo && byId.get(focus.wo)?.stage === 'untracked' ? byId.get(focus.wo) : undefined
  const base = reference ? [reference] : (groups.find(([key]) => key === tab)?.[1] || []).filter((o) => !scope || scope.has(o.wo))
  const text = search.trim().toLowerCase()
  const exact = base.find((o) => o.wo.toLowerCase() === text)
  const shown = base.filter(
    (o) =>
      (!department || o.dept === department) &&
      (stage === 'open' ? o.stage !== 'done' : !stage || o.card.status === stage) &&
      (exact
        ? o === exact
        : [
            o.wo,
            o.title,
            o.owner,
            dept(o),
            o.next_actor,
            o.next_step,
            o.stage,
            status(o).label,
            o.branch,
            ...(o.claims.length
              ? o.claims.flatMap((c) => [c.claimed_by_name, c.claimed_by_username, agentLabel(c), c.branch])
              : ['Not Checked Out']),
          ]
            .join(' ')
            .toLowerCase()
            .includes(text)),
  )
  const matches = new Set(shown.map((o) => o.wo))
  const filtered = !!(text || department || stage)
  const families = roots.filter((id) => [...family(id)].some((key) => matches.has(key)))
  const visible = [...matches]
  const closed = (id: string) => !expanded.has(id)
  const references = orders.filter((o) => o.stage === 'untracked')

  function card(o: Order, path: string, parent?: string, recovery?: RecoveryItem) {
    const id = o.wo
    const recoveries = recovery ? [recovery] : (pool?.items ?? []).filter(item => item.wo === id)
    const full = expanded.has(path)
    const shared = (parents.get(id) || []).filter((wo) => wo !== parent)
    const blockers = children.get(id) || []
    const note = shared.length > 0 && (
      <span className="shared">
        <GitFork size={14} />
        {parent ? 'Shared with' : 'Blocks'} <OrderRefs text={shared.join(', ')} />
      </span>
    )
    const discussions = requests.filter(r => r.wo === id)
    const held = discussions.some(r => r.required || r.state === 'escalated')
    const reviews = o.review.live
    const rounds = history.get(id) || []
    const related = full ? index.features.filter(t => index.links(t).some(l => l.wo === id)) : []
    const step = o.card.error_code === 'STATE_APPROVED_CHECKOUT_CLOSED' ? o.next_step
      : o.card.error_code ? 'Stuck · ' + o.card.error_code : blockers.length ? 'Waiting on ' + blockers.join(', ') : nextStep(o)
    const primary = step
    return (
      <WorkOrderCard card={o.card} production project={project} key={path} id={id} title={o.title || id}
        summary={[o.next_actor && 'Next actor · ' + o.next_actor, step].filter(Boolean) as string[]}
        expanded={full} onClick={() => expand((prev) => toggle(prev, path))}
        stamp={<span className="round">{reviews[0]?.round_label || o.owner || dept(o)}</span>}
        meta={<>
          {recoveries.map(item => <RecoveryBadge key={item.claim_id} item={item} />)}
          {note}
          {!!discussions.length && <span className={'dr-signal'+(held ? ' hold' : '')}>
            {discussions.length} department request{discussions.length === 1 ? '' : 's'}{held && ' · Delivery on hold'}
          </span>}
          {primary && o.stage !== 'done' && <span className="next"><OrderRefs text={primary} /></span>}
          {o.since && <time>{when(o.since)}</time>}
        </>}>
        {full && (
          <>
            {recoveries.map(item => <RecoveryDetails key={item.claim_id} item={item} />)}
            <div className="facts">
              <div><span className="label">Checkout</span><Ownership o={o} /></div>
              <div><span className="label">Department</span><span className="field"><Layers />{dept(o)}</span></div>
              <div><span className="label">Next actor</span>{o.next_actor || '—'}</div>
              <div><span className="label">In this stage since</span><time>{when(o.since)}</time></div>
            </div>
            <div className="action">
              <div>
                <span className="label">
                  <ArrowRight size={15} />
                  {o.stage === 'blocked' ? 'Blocker' : o.stage === 'done' ? 'Outcome' : 'Next step'}
                </span>
                <strong><OrderRefs text={step || status(o).label} /></strong>
              </div>
              <div className="buttons">
                {reviews.map((r) => (
                  <button className="button" key={r.id} onClick={() => open(r.id)}>
                    {r.round_label || rounds.find(round => round.id === r.id)?.title || 'Open review'} · {formatStatusLabel(r.status)}
                  </button>
                ))}
                {['reviewstudio','import'].includes(o.source) && (
                  <button className="button" onClick={() => setDesk(o)}><MessagesSquare size={14}/>
                    {discussions.length ? 'Department requests ('+discussions.length+')' :
                      o.stage === 'done' ? 'Department history' : 'Ask a department'}
                  </button>
                )}
                {o.source === 'reviewstudio' && (
                  <button className="button" onClick={() => showBrief(id)}>
                    Open brief
                  </button>
                )}
                {o.stage === 'ready' && !o.claims.length && !children.has(id) && (
                  <button
                    className="button"
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        await api.createClaim({
                          project_slug: project,
                          target_type: 'wo',
                          target_id: id,
                          work_order: id,
                          dept: o.dept,
                          branch: id.toLowerCase(),
                        })
                        select('Follow-ups')
                        query(id)
                        expand(new Set([id]))
                        setNotice(id + ' checked out.')
                      })
                    }
                  >
                    Check out
                  </button>
                )}
              </div>
            </div>
            {(blockers.length > 0 || parents.has(id)) && <div className="order-relations">
              {([['Waiting on', blockers], ['Blocks', parents.get(id) || []]] as const).map(([label, ids]) =>
                ids.map(wo => <div key={wo}>
                  <span>{label}</span><OrderLink wo={wo} /><strong>{byId.get(wo)?.title}</strong>
                </div>))}
            </div>}
            {related.map((t) => (
              <div className="related" key={targetKey(t)}>
                <button onClick={() => goRoadmap(t)}>
                  <Map size={15} />
                  Roadmap · {t.milestone_id} · {t.item_id} · {t.title}
                  {t.state === 'proposed' || index.links(t).some((l) => l.wo === id && l.state === 'proposed')
                    ? ' · Proposed'
                    : ''}
                  <ChevronRight size={14} />
                </button>
              </div>
            ))}
            <RelatedDocuments plan={plan} wo={id} ids={plan.links
              .filter((l) => l.wo === id && l.state === 'confirmed' && index.features.some(
                (f) => f.state === 'confirmed' && f.item_id === l.feature_id && f.milestone_id === l.milestone_id))
              .flatMap((l) => [l.feature_id, l.milestone_id])} />
            {!!o.integration_holds?.length && o.review.live.some(r => r.status === 'approved') && (
              <div className="shared-details">Integration on hold · {o.integration_holds.join(' ')}</div>
            )}
            {rounds.length > 0 && (
              <details className="extra">
                <summary>
                  <ChevronRight />
                  <History />
                  Review history <span className="count">{rounds.length}</span>
                </summary>
                <div className="replies order-history">
                  {rounds.map(round => (
                    <div key={round.id}>
                      <div className="line">
                        <span className={`pill ${statusPillClass(round.status)}`}>{formatStatusLabel(round.status)}</span>
                        {reviews.some(r => r.id === round.id) && <strong>Current</strong>}
                        <time dateTime={round.created_at}>{when(round.created_at)}</time>
                      </div>
                      <button onClick={() => open(round.id)}>
                        {round.round_label && round.round_label + ' · '}{round.title}
                      </button>
                    </div>
                  ))}
                </div>
              </details>
            )}
            {o.result_count > 0 && (
              <DepartmentResults url={url + '/results/' + id} count={o.result_count} />
            )}
            {o.pending_replies.length > 0 && (
              <details className="extra">
                <summary>
                  <ChevronRight />
                  <MessagesSquare />
                  Feedback <span className="count">{o.pending_replies.length}</span>
                </summary>
                <div className="replies">
                  {o.pending_replies.map((r) => (
                    <div key={r.id}>
                      <div className="line">
                        <strong>{recipient(r)}</strong> · {when(r.created_at)} · {r.decision.replaceAll('_', ' ')}
                        {!r.collected_at && ' · Uncollected'}
                        {r.round_live === false && ' · Earlier round'}
                        <button onClick={() => open(r.review_id)}>View review</button>
                      </div>
                      <p>{replyText(r)}</p>
                      {o.next_step !== r.next_step && <p className="muted">{r.next_step}</p>}
                    </div>
                  ))}
                </div>
              </details>
            )}
            {data.can_author_orders && (o.source === 'reviewstudio' || o.source === 'import') && (
              <OrderLinks index={index} wo={id} reload={reload} />
            )}
            <details className="extra">
              <summary>
                <ChevronRight />
                <FolderGit2 />
                Technical details
                {!!o.findings.length && <span className="warning">{o.findings.length} findings</span>}
              </summary>
              <div className="technical">
                {o.claims.map((c) => (
                  <div key={c.id}>
                    <span className="label">
                      Checkout #{c.id} · Updated {when(c.heartbeat_at || c.claimed_at)}
                    </span>
                    <code>{c.branch || 'No checkout branch'}</code>
                    <div>{c.paths.length} reserved paths</div>
                    <ul>
                      {c.paths.map((p) => (
                        <li key={p}>
                          <code>{p}</code>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
                <div className="tech-grid">
                  <div>
                    <span className="label">Git status at import</span>
                    {o.git_status || '—'}
                  </div>
                  <div>
                    <span className="label">Work branch</span>
                    <code>{o.handoff.branch || o.branch || '—'}</code>
                  </div>
                  <div>
                    <span className="label">Revision</span>
                    <code>{o.handoff.revision || o.revision || '—'}</code>
                  </div>
                </div>
                <div>
                  Worker · {o.worker_state} {o.worker_note}
                </div>
                {!!o.handoff.incomplete_checks.length && (
                  <div>Incomplete checks · {o.handoff.incomplete_checks.join(' · ')}</div>
                )}
                {!!o.findings.length && (
                  <ul>
                    {o.findings.map((f, i) => (
                      <li key={i}>{f}</li>
                    ))}
                  </ul>
                )}
              </div>
            </details>
          </>
        )}
      </WorkOrderCard>
    )
  }

  function branch(id: string, path = id, parent?: string): React.ReactNode {
    const kids = children.get(id) || []
    const hidden = folded.has(path)
    return (
      <li
        key={path}
        className={'node ' + (parent ? 'child' : 'root') + ((filtered || scope) && matches.has(id) ? ' hit' : '')}
      >
        <div className={kids.length ? 'parent' : 'leaf'}>
          {card(byId.get(id)!, path, parent)}
          {!!kids.length && (
            <button
              className="branch"
              aria-expanded={!hidden}
              aria-label={(hidden ? 'Show' : 'Hide') + ' blockers for ' + id}
              onClick={() => fold((prev) => toggle(prev, path))}
            >
              <GitFork size={14} />
              {kids.length}
              <span className="waiting">{kids.length === 1 ? 'blocker' : 'blockers'}</span>
              <ChevronDown size={14} />
            </button>
          )}
        </div>
        {!hidden && !!kids.length && (
          <ul className="branches" aria-label={'Blocking ' + id}>
            {kids.map((child) => branch(child, path + '/' + child, id))}
          </ul>
        )}
      </li>
    )
  }
  return (
    <section className={'team-view production-view' + (single ? ' single-order' : '')}>
      {error && (
        <p role="alert" className="team-alert">
          {error}
        </p>
      )}
      {notice && <p role="status">{notice}</p>}
      {auth.pending_requests.map(r => (
        <section key={r.id} className="producer-request" aria-label={'Producer request #' + r.id}>
          <div className="request-heading">
            <strong>{isDirector ? 'Awaiting your approval' : 'Awaiting owner approval'}</strong>
            <span>Request #{r.id} · {when(r.created_at)}</span>
          </div>
          <div><b>{producerLabel(r.client)}</b> · {r.max_workers} worker{r.max_workers === 1 ? '' : 's'} · {r.duration_minutes} min · from {r.requested_by_name}</div>
          <div>{r.scope.length ? 'Selected orders · ' + r.scope.join(', ') : 'Whole game · includes newly ready orders'}</div>
          {r.reason && <div className="request-reason">{r.reason}</div>}
          {isDirector && (
            <div className="request-actions">
              <button className="btn primary" disabled={busy} onClick={() => decide(r, true)}>
                {r.scope.length ? 'Approve selected orders' : 'Approve whole game'} · {r.duration_minutes} min
              </button>
              <button className="btn" disabled={busy} onClick={() => decide(r, false)}>Decline</button>
            </div>
          )}
        </section>
      ))}
      <div className="page-title">
        <div>
          <div className="eyebrow">{project} / Production</div>
          <h1>Production</h1>
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {!single && <button className="btn" onClick={() => setDesk('all')}>
            <MessagesSquare size={14}/> Department requests{requests.length ? ' ('+requests.length+')' : ''}
          </button>}
          {!single && briefs.length > 0 && (
            <select
              aria-label="Open work order brief"
              className="btn"
              value=""
              style={{ maxWidth: 'min(265px, 78vw)' }}
              onChange={(e) => {
                if (e.target.value) showBrief(e.target.value)
              }}
            >
              <option value="">Work order briefs ({briefs.length})</option>
              {briefs.map((o) => (
                <option key={o.wo} value={o.wo}>
                  {o.wo} · {o.title}
                </option>
              ))}
            </select>
          )}
          {!single && data?.can_author_orders && (
            <button className="btn primary" onClick={() => showBrief('')}>
              New work order
            </button>
          )}
          <button
            className="btn"
            onClick={() => {
              setError('')
              reload()
            }}
          >
            <RefreshCw size={14} /> Refresh
          </button>
        </div>
      </div>
      {desk && <DepartmentRequests project={project} order={desk === 'all' ? undefined : desk}
        close={() => setDesk(null)} reload={reload}/>}
      {data && brief !== null && (
        <WorkOrderBrief
          project={project}
          wo={brief}
          departments={data.departments}
          targets={index.items.filter((t) => t.state === 'confirmed')}
          open={open}
          close={() => showBrief(null)}
          saved={(wo) => {
            setNotice(wo + (brief ? ' · Brief updated.' : ' · Created and ready for checkout.'))
            if (!brief) {
              select('Ready')
              query(wo)
              expand(new Set([wo]))
            }
            showBrief(null)
            reload()
          }}
        />
      )}
      <div className="planning">
        {!single && <div className="session-bar">
          <button className="session button" aria-expanded={controls} onClick={() => {
            if (shortcut === 'session') clearShortcut()
            setControls(!controls)
          }}>
            {session ? <Play size={15} /> : <CirclePause size={15} />} Supervised run {session && `· Key ${session.holder_key_id} · ${session.scope.join(', ') || 'Whole game'}`} ·{' '}
            {session?.recovery ? phases[session.recovery.phase] : session ? (session.contact_lost ? 'Heartbeat overdue' : 'Active') : 'Off'}
            <ChevronDown size={15} />
          </button>
          {session && isDirector && (
            <button
              disabled={busy}
              className="btn sm"
              onClick={() => {
                if (
                  confirm('Stop this production session? The producer is told to stop at its next heartbeat.')
                )
                  revoke(session.grant_id)
              }}
            >
              <Square size={12} /> Stop
            </button>
          )}
          <button className="button" aria-expanded={pending} onClick={() => setPending(!pending)}>
            {data.director_queue.length} awaiting review
            <ChevronDown size={15} />
          </button>
          {!!data.conflicts.length && (
            <button className="button" onClick={() => setControls(true)}>
              {data.conflicts.length} conflicts
            </button>
          )}
        </div>}
      </div>
      {!single && session?.recovery && <RecoveryPanel session={session} />}
      {!single && auth.sessions?.filter(s => s.id !== session?.id && !s.expired).map(s => (
        <div className="planning" key={s.id}>
          <div className="session-bar">
            <strong>{s.client} · Key {s.holder_key_id} · {s.scope.join(', ')}</strong>
            <span>{s.contact_lost ? 'Heartbeat overdue' : `${s.occupied_workers} of ${s.max_workers} workers · until ${when(s.expires_at)}`}</span>
            {isDirector && <button disabled={busy} className="btn sm" onClick={() => {
              if (confirm(`Stop the supervised run for ${s.scope.join(', ')} at its next heartbeat?`)) revoke(s.grant_id)
            }}><Square size={12} /> Stop</button>}
          </div>
          {s.recovery && <RecoveryPanel session={s} />}
        </div>
      ))}
      {!single && !session && auth.last_handoff?.recovery && (
        <section className="producer-recovery" aria-label="Last producer handoff">
          <strong>{auth.last_handoff.client} · {auth.last_handoff.recovery.computer} · Session ended</strong>
          <p>{auth.last_handoff.reason} · {when(auth.last_handoff.ended_at)}</p>
          {auth.last_handoff.recovery.phase === 'blocked' && (
            <p>Last hold · {auth.last_handoff.recovery.reason}</p>
          )}
          {auth.last_handoff.recovery.last_result && <p>Last result · {auth.last_handoff.recovery.last_result}</p>}
          <SavedWork status={auth.last_handoff.recovery} expanded />
        </section>
      )}
      {resume.length > 0 && (
        <section className="planning resume-orders" aria-label="Work to resume">
          <h2>Work to resume</h2>
          <div className="cards">
            {resume.map(item => {
              const order = byId.get(item.wo)
              const path = 'resume:' + item.claim_id
              if (order) return card(order, path, undefined, item)
              // A saved checkout can outlive its imported order. Keep the handoff accessible.
              const full = expanded.has(path)
              return (
                <WorkOrderCard key={path} production project={project} id={item.wo} title="Saved checkout"
                  expanded={full} onClick={() => expand(prev => toggle(prev, path))}
                  status={!full && <RecoveryBadge item={item} />}>
                  {full && <RecoveryDetails item={item} />}
                </WorkOrderCard>
              )
            })}
          </div>
        </section>
      )}
      {pending && (
        <section className="panel">
          {!data.director_queue.length && <p>No reviews are waiting.</p>}
          {data.director_queue.map((q) => (
            <div key={q.review_id} className="team-line">
              <OrderLink wo={q.wo} />
              <button className="btn ghost" onClick={() => open(q.review_id)}>
                {byId.get(q.wo)?.title || q.title}
              </button>
              <span>
                {q.questions ? q.questions + ' questions' : 'Preview'} · {when(q.since)}
              </span>
            </div>
          ))}
        </section>
      )}
      {controls && (
        <>
          <section className="panel" style={{ marginBottom: 16, padding: 14 }}>
            <div className="team-line">
              <strong>
                Imported order status kept by{' '}
                {data.status_owner === 'reviewstudio' ? 'ReviewStudio' : 'Git order files'}
              </strong>
              <span className="muted">
                {data.status_owner === 'reviewstudio'
                  ? 'Git gets a copy at each checkpoint.'
                  : 'New orders created here are managed in ReviewStudio.'}
              </span>
              {isDirector &&
                (data.status_owner === 'reviewstudio' ? (
                  <button
                    disabled={busy}
                    className="btn sm"
                    onClick={() => {
                      if (confirm('Hand status back to the Git order files? Imports will overwrite status again.'))
                        setOwner('git')
                    }}
                  >
                    Return status to Git
                  </button>
                ) : (
                  <button
                    disabled={busy || !data.sources.imported_orders}
                    className="btn sm"
                    onClick={() => {
                      if (
                        confirm(
                          "Let ReviewStudio keep each order's live status? Each order starts from its current Git status. The producer must then stop editing status lines in Git and run board.py --sync-status at checkpoints.",
                        )
                      )
                        setOwner('reviewstudio')
                    }}
                  >
                    Let ReviewStudio keep status
                  </button>
                ))}
            </div>
          </section>
          <section className="panel" style={{ marginBottom: 16, padding: 14 }}>
            <div className="team-line">
              {pool && isDirector && (
                <label style={{ flexBasis: '100%' }}>
                  <input type="checkbox" disabled={busy} checked={pool.enabled} onChange={() => {
                    if (!pool.enabled && !confirm('Allow unused new reservations and verified clean handoffs to return to the shared pool? Existing checkouts stay unchanged.')) return
                    run(() => req(url + '/idle-pool', { method: 'PUT', body: JSON.stringify({
                      enabled: !pool.enabled, warning_minutes: pool.warning_minutes, return_minutes: pool.return_minutes,
                    }) }))
                  }} /> Return unused work to the shared pool
                  <div className="muted">Warn after {pool.warning_minutes} minutes. Check for return after {pool.return_minutes} minutes or on lost contact. Unverified work stays protected.</div>
                </label>
              )}
              {session ? <Play size={16} /> : <CirclePause size={16} />}
              <strong>{session ? `Authorized session · ${session.client}` : 'Paused'}</strong>
              <span className="muted">
                {session ? `until ${when(session.expires_at)}` : 'No active producer session.'}
              </span>
            </div>
            {session && (
              <div className="team-line">
                <span>
                  Key {session.holder_key_id} · fence {session.fence} · {session.occupied_workers} of {session.max_workers} worker slots in use
                </span>
                <span>Last contact {when(session.heartbeat_at)}</span>
                {session.contact_lost && !session.recovery && <strong role="alert" style={{ color: 'var(--amber)' }}>Heartbeat overdue. Check the runner before restarting work.</strong>}
                {session.scope.length > 0 && <span>Scope: {session.scope.join(', ')}</span>}
              </div>
            )}
            <p className="muted">
              {automatic.length
                ? 'Online listeners set to automatic delivery for replies — ' +
                  automatic.map((r) => r.name || `key ${r.key_id}`).join(', ')
                : 'No automatic reply listener online.'}
            </p>
            <p className="muted">
              Connected producers report confirmed quota pauses and reset times. Check-ins show connectivity.
            </p>
            {data.capacity.runners
              .filter((r) => r.quota_until)
              .map((r) => (
                <p key={r.key_id} className="muted">
                  <strong>{r.name || `Key ${r.key_id}`}</strong> · Quota reached. Expected reset{' '}
                  {new Date(r.quota_until! * 1000).toLocaleString()}.
                  {r.mode === 'manual' && ' Delivery will stay manual.'}
                </p>
              ))}
            {auth.grants.map((g) => (
              <div key={g.id} className="team-line">
                <span className="pill green">Approved #{g.id}</span>
                <span>
                  {g.client} · key {g.holder_key_id}
                </span>
                <span className="muted">not started · expires {when(g.expires_at)}</span>
                {isDirector && (
                  <button disabled={busy} className="btn sm" onClick={() => revoke(g.id)}>
                    Withdraw
                  </button>
                )}
              </div>
            ))}
            {auth.last_handoff && (
              <p className="muted">
                Last handoff ({auth.last_handoff.client}, {when(auth.last_handoff.ended_at)}):{' '}
                {auth.last_handoff.summary || auth.last_handoff.reason}
              </p>
            )}
          </section>
          {data.conflicts.length > 0 && (
            <>
              <h2>Conflicts to reconcile</h2>
              {data.conflicts.map((c) => (
                <div key={c.id} className="team-line">
                  <span className="pill red"><OrderLink wo={c.wo} /></span>
                  <span>{c.detail}</span>
                  <span className="muted">{when(c.created_at)}</span>
                  <button disabled={busy} className="btn sm" onClick={() => resolve(c.id)}>
                    Mark reconciled
                  </button>
                </div>
              ))}
            </>
          )}
          <h2>Runners</h2>
          {!data.capacity.runners.length && (
            <p className="muted">No listener has connected. Native clients report through worker runs.</p>
          )}
          {data.capacity.runners.map((r) => (
            <div key={r.key_id} className="team-line">
              <strong>{r.name || `Key ${r.key_id}`}</strong>
              <span>{r.client || '—'}</span>
              <span className={'pill ' + (r.online ? 'green' : '')}>
                {r.online ? (r.busy ? 'busy' : 'online') : 'offline'}
              </span>
              <span>{r.effective_mode ?? r.mode}</span>
              <span className="muted">last seen {when(r.last_seen)}</span>
            </div>
          ))}
        </>
      )}
      <div className="planning">
        {focus && (
          <div className="results">
            {focus.feature ? <button onClick={() => goRoadmap(focus.feature)}>
              ← Back to{' '}
              {[focus.feature.milestone_id, focus.feature.item_id, focus.feature.title].join(' · ')}
            </button> : reference ? <span>Historical reference</span> : null}
            {saved && saved.tab !== 'All orders' && <button onClick={restore}>← {saved.tab}</button>}
            {saved && saved.tab === 'All orders' && (saved.department || saved.stage || saved.search) && <button onClick={restore}>Restore filters</button>}
            <button onClick={() => select('All orders')}>All work orders ({tracked.length})</button>
            {single && focus.wo && (parents.has(focus.wo) || children.has(focus.wo)) && (
              <button onClick={() => { select('Dependencies'); query(focus.wo!) }}>
                <Network size={14} /> View dependencies
              </button>
            )}
          </div>
        )}
        {!single && <>
        <nav aria-label="Work order groups">
          {groups.map(([name, list]) => (
            <button key={name} aria-pressed={name === tab} onClick={() => { clearShortcut(); select(name) }}>
              {name === 'Dependencies' && <Network size={15} />}
              {name}
              <span className="count">{name === 'Dependencies' ? edges.length : list.length}</span>
            </button>
          ))}
        </nav>
        <div className="tools">
          <div className="search">
            <Search size={16} />
            <input
              aria-label="Filter production"
              value={search}
              placeholder="Search by WO, title or owner"
              onChange={(e) => {
                fold(new Set())
                query(e.target.value)
              }}
            />
            {search && (
              <button aria-label="Clear search" onClick={() => query('')}>
                <X size={15} />
              </button>
            )}
          </div>
          <label>
            <Filter size={14} />
            <select
              value={stage}
              aria-label="Stage"
              onChange={(e) => {
                fold(new Set())
                if (shortcut === 'open') clearShortcut()
                setStage(e.target.value)
              }}
            >
              <option value="">All statuses</option>
              <option value="open">All open ({base.filter(o => o.stage !== 'done').length})</option>
              {Object.keys(stages)
                .filter((k) => stage === k || base.some((o) => o.card.status === k))
                .map((k) => (
                  <option value={k} key={k}>
                    {stages[k].label} ({base.filter((o) => o.card.status === k).length})
                  </option>
                ))}
            </select>
            <ChevronDown size={14} />
          </label>
          <label>
            <Layers size={14} />
            <select
              value={department}
              aria-label="Department"
              onChange={(e) => {
                fold(new Set())
                choose(e.target.value)
              }}
            >
              <option value="">All departments</option>
              {[...new Set([...base.map((o) => o.dept), department])]
                .filter(Boolean)
                .sort()
                .map((k) => (
                  <option value={k} key={k}>
                    {data.departments.find((d) => d.id === k)?.name || k} ({base.filter((o) => o.dept === k).length})
                  </option>
                ))}
            </select>
            <ChevronDown size={14} />
          </label>
          <div className="controls">
            <button
              disabled={tree ? !folded.size : !visible.some(closed)}
              onClick={() => (tree ? fold(new Set()) : expand(new Set(visible)))}
            >
              <ChevronsUpDown size={15} />
              Expand all
            </button>
            <button
              disabled={tree ? !families.some((id) => !folded.has(id)) : !expanded.size}
              onClick={() => {
                if (tree) fold(new Set(families))
                expand(new Set())
              }}
            >
              <ChevronsDownUp size={15} />
              Collapse all
            </button>
          </div>
        </div>
        {filtered && (
          <div className="results">
            {shown.length} of {base.length} orders {tree && '· Showing related orders for context'}
            <button onClick={() => { clearShortcut(); reset(tab) }}>Clear filters</button>
          </div>
        )}
        </>}
        {tree ? (
          <div className="cards tree">
            <div className="hint">
              <Network size={16} />
              {edges.length} dependencies across {groups[1][1].length} work orders. Each parent is waiting on the
              order beneath it.
            </div>
            <ul className="forest">{families.map((id) => branch(id))}</ul>
          </div>
        ) : (
          <div className="cards">{shown.map((o) => card(o, o.wo))}</div>
        )}
        {!shown.length && <p className="empty">{focus?.wo && !byId.has(focus.wo)
          ? 'This work order is unavailable in this game.' : 'No matching orders in ' + tab.toLowerCase() + '.'}</p>}
        {tree &&
          index.plan.dependencies
            .filter((d) => d.state === 'proposed')
            .map((d) => (
              <p className="hint" key={d.waiting_wo + d.prerequisite_wo}>
                Proposed · <OrderLink wo={d.waiting_wo} /> may depend on <OrderLink wo={d.prerequisite_wo} /> · {d.reason_md}
              </p>
            ))}
        <footer>
          {!single && !!references.length && (
            <details>
              <summary>
                <ChevronRight />
                Other references ({references.length})
              </summary>
              {references.map((o) => (
                <span className="ref" key={o.wo}>
                  <OrderLink wo={o.wo} />
                </span>
              ))}
            </details>
          )}
          <span>
            Snapshot {when(data.generated_at)} · Event {data.cursor}
          </span>
        </footer>
      </div>
      {!single && data.unlinked_pending_replies.length > 0 && (
        <>
          <h2>Answers not linked to a work order</h2>
          {data.unlinked_pending_replies.map((r) => (
            <div key={r.id} className="team-line">
              <button className="btn ghost" onClick={() => open(r.review_id)}>
                Open review
              </button>
              <strong>{recipient(r)}</strong>
              <span>{r.decision.replaceAll('_', ' ')}</span>
              <span className="muted">{replyText(r)}</span>
              <span>{r.next_step}</span>
            </div>
          ))}
        </>
      )}
    </section>
  )
}
