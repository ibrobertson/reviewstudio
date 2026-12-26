import { TicketAssignment } from './TicketAssignment'
import { WorkOrderCard, WorkOrderFields } from './WorkOrderCard'
import { workStatus } from './workStatus'
import type { ClaimItem } from '../types'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ArrowRight, CheckCircle2, ExternalLink, GitBranch, Lock, Plus, Unlock } from 'lucide-react'
import type { BoardPayload, DeptBoardData } from '../types'
import { api, formatLeaseRemaining, formatRelativeTime, normReviewId, statusPillClass } from '../api'
import { errorMessage, safeHttpUrl, sanitizeHtml } from '../utils'

interface BoardViewProps {
  projectSlug: string
  refreshKey?: number
  onOpenDept: (deptId: string) => void
  onOpenReview: (reviewId: string) => void
  onNewTicket: () => void
}

export function BoardView({ projectSlug, refreshKey = 0, onOpenDept, onOpenReview, onNewTicket }: BoardViewProps) {
  const [data, setData] = useState<BoardPayload | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadErr, setLoadErr] = useState('')
  const [woStatusFilter, setWoStatusFilter] = useState('all')
  const [woDeptFilter, setWoDeptFilter] = useState('')
  const [expanded, setExpanded] = useState<Set<string>>(new Set())
  const [expandAllBacklogs, setExpandAllBacklogs] = useState(false)
  const [claimErr, setClaimErr] = useState('')
  const [busyClaimKey, setBusyClaimKey] = useState('')
  const reqSeqRef = useRef(0)

  const reload = useCallback(() => {
    const seq = ++reqSeqRef.current
    setLoadErr('')
    api
      .getBoard(projectSlug)
      .then((res) => {
        if (seq !== reqSeqRef.current) return
        setData(res)
      })
      .catch((ex) => {
        if (seq !== reqSeqRef.current) return
        setData(null)
        setLoadErr(errorMessage(ex, 'Failed to load studio board.'))
      })
      .finally(() => {
        if (seq === reqSeqRef.current) setLoading(false)
      })
  }, [projectSlug])

  useEffect(() => {
    setData(null)
    setExpanded(new Set())
    setLoading(true)
    reload()
  }, [projectSlug, reload])

  useEffect(() => {
    if (refreshKey > 0) reload()
  }, [refreshKey, reload])

  const depts = data?.board?.depts
  const deptEntries = useMemo(
    () => (depts ? (Object.entries(depts) as Array<[string, DeptBoardData]>) : []),
    [depts],
  )

  const uniqueOrders = useMemo(() => {
    const allOrders = deptEntries.flatMap(([depId, d]) =>
      (d.orders || []).map((o) => ({ ...o, dept: depId })),
    )
    const dedup = Array.from(new Map(allOrders.map((o) => [o.id, o])).values())
    dedup.sort((a,b) => (a.card?.status || a.status).localeCompare(b.card?.status || b.status)
      || a.id.localeCompare(b.id, undefined, {numeric:true}))
    return dedup
  }, [deptEntries])

  const filteredOrders = useMemo(
    () =>
      uniqueOrders.filter((o) => {
        if (woStatusFilter !== 'all' && (o.card?.status || o.status) !== woStatusFilter) return false
        if (woDeptFilter && o.dept !== woDeptFilter) return false
        return true
      }),
    [uniqueOrders, woStatusFilter, woDeptFilter],
  )

  const activeClaims = data?.active_claims || []
  const claimByWo = useMemo(() => {
    const m = new Map<string, (typeof activeClaims)[number]>()
    for (const c of activeClaims) {
      if (c.work_order) m.set(c.work_order.toUpperCase(), c)
      if (c.target_type === 'wo') m.set(c.target_id.toUpperCase(), c)
    }
    return m
  }, [activeClaims])

  const quickCheckout = async (targetId: string, dept = '') => {
    const key = `wo:${targetId}`
    setBusyClaimKey(key)
    setClaimErr('')
    try {
      await api.createClaim({
        project_slug: data?.project_slug || projectSlug,
        target_type: 'wo',
        target_id: targetId,
        work_order: targetId,
        dept,
        branch: targetId.toLowerCase(),
      })
      reload()
    } catch (ex) {
      setClaimErr(errorMessage(ex))
    } finally {
      setBusyClaimKey('')
    }
  }

  const releaseClaim = async (claimId: number) => {
    setBusyClaimKey(`rel:${claimId}`)
    setClaimErr('')
    try {
      await api.releaseClaim(claimId)
      reload()
    } catch (ex) {
      setClaimErr(errorMessage(ex))
    } finally {
      setBusyClaimKey('')
    }
  }

  const completeClaim = async (claimId: number) => {
    setBusyClaimKey(`done:${claimId}`)
    setClaimErr('')
    try {
      await api.completeClaim(claimId)
      reload()
    } catch (ex) {
      setClaimErr(errorMessage(ex))
    } finally {
      setBusyClaimKey('')
    }
  }

  function toggle(key: string) {
    setExpanded(prev => {
      const next = new Set(prev)
      if (!next.delete(key)) next.add(key)
      return next
    })
  }

  function reserved(c: ClaimItem) {
    const key = 'checkout-'+c.id
    const pr = safeHttpUrl(c.pr_url)
    return <WorkOrderCard key={key} card={c.card} project={c.project_slug}
      id={c.work_order || c.target_id} title={c.target_type==='ticket'?'Ticket':'Checkout'}
      expanded={expanded.has(key)} onClick={()=>toggle(key)}
      status={workStatus(c.checkout_status).label}
      meta={<>{!c.card && <WorkOrderFields holder={c.claimed_by_name} agent={c.agent_name} department={c.dept}/>}
        {c.state === 'active' && <span className="co-time">{c.pool_managed ? 'Idle return · See Production' : formatLeaseRemaining(c.remaining_seconds)}</span>}</>}>
      {expanded.has(key) && <div className="board-tools">
        <WorkOrderFields holder={c.claimed_by_name} agent={c.agent_name} department={c.card?.department || c.dept}/>
        {c.error_code && <strong className="co-warning">{c.error_code}</strong>}
        {c.note && <span>{c.note}</span>}
        {c.branch && <span className="pill mono"><GitBranch size={10}/> {c.branch}</span>}
        {pr && <a className="btn sm" href={pr} target="_blank" rel="noopener noreferrer"><ExternalLink size={12}/>PR</a>}
        {c.paths.length > 0 && <span className="mono muted">{c.paths.join(', ')}</span>}
        {c.target_type==='review' && <button className="btn sm" onClick={()=>onOpenReview(c.target_id)}>Open review</button>}
        <button className="btn sm" disabled={!!busyClaimKey} onClick={()=>completeClaim(c.id)}><CheckCircle2 size={13}/>Complete</button>
        <button className="btn sm" disabled={!!busyClaimKey} onClick={()=>releaseClaim(c.id)}><Unlock size={13}/>Release</button>
      </div>}
    </WorkOrderCard>
  }

  if (loading && !data) {
    return <p className="muted">Loading studio board…</p>
  }
  if (loadErr) {
    return (
      <div className="panel" style={{ padding: 24 }}>
        <div className="community-error" style={{ marginBottom: 12 }}>{loadErr}</div>
        <button type="button" className="btn" onClick={reload}>Retry</button>
      </div>
    )
  }
  if (!data || !data.board || !data.board.depts) {
    return (
      <>
        {activeClaims.length > 0 && (
          <div className="panel" style={{ padding: 16, marginBottom: 18 }}>
            <div className="eyebrow" style={{ marginBottom: 8 }}>Active Checkouts ({activeClaims.length})</div>
            <div className="checkout-list">{activeClaims.map(reserved)}</div>
          </div>
        )}
        <div className="panel" style={{ padding: 28 }}>
          <h2 style={{ marginBottom: 8 }}>No Studio Board Published Yet</h2>
          <p className="subtitle">
            Push a board snapshot with <code>send_review.py --game "&lt;Game&gt;" --board</code> (or{' '}
            <code>POST /api/projects/{projectSlug}/board</code>) to display milestones, department backlogs, work orders,
            and the roadmap here.
          </p>
        </div>
      </>
    )
  }

  const deptName = (id: string) => data.departments.find((d) => d.id === id)?.name || id
  const ms = data.board.milestone || 'Snapshot'
  const allMilestones = Array.from(
    new Set(deptEntries.flatMap(([, d]) => Object.keys(d.by_milestone || {}))),
  ).sort((a, b) => a.localeCompare(b, undefined, { numeric: true, sensitivity: 'base' }))

  // Published backlog totals and active work orders count different records.
  const backlog = deptEntries.reduce(
    (acc, [, d]) => {
      acc.open += d.open || 0
      acc.cur_open += d.cur_open || 0
      acc.in_progress += d.in_progress || 0
      acc.done += d.done || 0
      acc.total += d.total || 0
      return acc
    },
    { open: 0, cur_open: 0, in_progress: 0, done: 0, total: 0 },
  )
  const waitingOrders = uniqueOrders.filter((o) => o.card ? o.card.status === 'awaiting_review' : o.status === 'waiting on user').length
  const pctDone = backlog.total > 0 ? Math.round((backlog.done / backlog.total) * 100) : 0
  const woStatuses = Array.from(new Set(uniqueOrders.map((o) => o.card?.status || o.status)))

  return (
    <>
      <div className="page-title">
        <div>
          <div className="eyebrow">{data.project_name} / STUDIO</div>
          <h1>Roadmap & Board</h1>
          <p className="subtitle">
            Milestone progress, department backlogs, active work orders, and filed tickets.
          </p>
        </div>
      </div>

      <div className="kpis" role="group" aria-label="Work orders and checkouts">
        <div className="kpi">Current Milestone<b className="mono">{data.current_milestone || '—'}</b></div>
        <div className="kpi">Active Work Orders<b className="mono">{uniqueOrders.length}</b></div>
        <div className={`kpi ${waitingOrders ? 'warn' : ''}`}>WOs Waiting on You<b className="mono">{waitingOrders}</b></div>
        <div className="kpi">Active Checkouts<b className="mono">{activeClaims.length}</b></div>
      </div>

      {claimErr && (
        <div style={{ marginBottom: 14, padding: '8px 12px', borderRadius: 6, background: '#4a2626', color: '#f6a09a', fontSize: 12 }}>
          {claimErr}
        </div>
      )}

      {activeClaims.length > 0 && (
        <>
          <div className="section-head">
            <h2>Active Checkouts (Live Team Work)</h2>
            <span className="subcount mono">{activeClaims.length} active</span>
          </div>
          <div className="checkout-list">{activeClaims.map(reserved)}</div>
        </>
      )}

      <div className="section-head">
        <h2>Backlog Summary by Department</h2>
        {data.board.updated && <span className="subcount mono">Backlog snapshot {data.board.updated}</span>}
      </div>
      <div className="kpis" role="group" aria-label="Backlog entries">
        <div className="kpi">Open Entries<b className="mono">{backlog.open}</b></div>
        <div className="kpi">{ms} Open Entries<b className="mono">{backlog.cur_open}</b></div>
        <div className="kpi">In Progress<b className="mono">{backlog.in_progress}</b></div>
        <div className="kpi">
          Done ({pctDone}%)
          <b className="mono">{backlog.done}</b>
          <div className="progress-track" style={{ marginTop: 6 }}>
            <div className="progress-fill" style={{ width: `${pctDone}%` }} />
          </div>
        </div>
      </div>
      <div className="section-head">
        <span className="subcount">Click any row to filter that department's reviews</span>
      </div>
      <div className="panel" style={{ marginBottom: 26, overflowX: 'auto' }}>
        <table className="table">
          <thead>
            <tr>
              <th>Department</th>
              <th>Progress</th>
              <th className="num">Open</th>
              {allMilestones.map((m) => (
                <th key={m} className="num">{m} Open</th>
              ))}
              <th className="num">In Progress</th>
              <th className="num">Waiting WOs</th>
              <th className="num">Done</th>
              <th className="num">Total</th>
            </tr>
          </thead>
          <tbody>
            {deptEntries.map(([depId, d]) => {
              const dpct = d.total && d.total > 0 ? Math.round(((d.done || 0) / d.total) * 100) : 0
              return (
                <tr key={depId} className="clickable" onClick={() => onOpenDept(depId)}>
                  <td><strong>{deptName(depId)}</strong></td>
                  <td style={{ minWidth: 110 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 7 }}>
                      <div className="progress-track" style={{ flex: 1 }}>
                        <div className="progress-fill" style={{ width: `${dpct}%` }} />
                      </div>
                      <span className="mono muted" style={{ fontSize: 10.5, width: 32, textAlign: 'right' }}>{dpct}%</span>
                    </div>
                  </td>
                  <td className="num mono">{d.open || 0}</td>
                  {allMilestones.map((m) => (
                    <td key={m} className="num mono">{d.by_milestone?.[m] || '—'}</td>
                  ))}
                  <td className="num mono">{d.in_progress || '—'}</td>
                  <td
                    className="num mono"
                    style={{ color: d.waiting ? 'var(--red)' : undefined, fontWeight: d.waiting ? 700 : undefined }}
                  >
                    {d.waiting || '—'}
                  </td>
                  <td className="num mono">{d.done || 0}</td>
                  <td className="num mono">{d.total || 0}</td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <div className="section-head">
        <h2>Active Work Orders</h2>
        <span className="subcount mono">{filteredOrders.length} / {uniqueOrders.length}</span>
        <div style={{ marginLeft: 'auto', display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          <select
            aria-label="Filter work orders by status"
            value={woStatusFilter}
            onChange={(e) => setWoStatusFilter(e.target.value)}
            style={{ height: 28, fontSize: 11.5, padding: '0 7px' }}
          >
            <option value="all">All statuses</option>
            {woStatuses.map((s) => (
              <option key={s} value={s}>{uniqueOrders.some(o=>o.card?.status===s) ? workStatus(s).label : s}</option>
            ))}
          </select>
          <select
            aria-label="Filter work orders by department"
            value={woDeptFilter}
            onChange={(e) => setWoDeptFilter(e.target.value)}
            style={{ height: 28, fontSize: 11.5, padding: '0 7px' }}
          >
            <option value="">All departments</option>
            {deptEntries.map(([depId]) => (
              <option key={depId} value={depId}>{deptName(depId)}</option>
            ))}
          </select>
        </div>
      </div>
      <div className="checkout-list">
        {!filteredOrders.length && <p className="muted">No work orders match the current filter.</p>}
        {filteredOrders.map(o => {
          const claim = claimByWo.get(o.id.toUpperCase())
          const review = normReviewId(o.review)
          return <WorkOrderCard key={o.id} id={o.id} title={o.title} project={data.project_slug} card={o.card}
            expanded={expanded.has(o.id)} onClick={()=>toggle(o.id)} status={o.status}
            meta={<>{!o.card && deptName(o.dept)}{!!o.waits_for?.length && <span className="co-warning">Waiting for {o.waits_for.join(', ')}</span>}</>}>
            {expanded.has(o.id) && <div className="board-tools">
              <WorkOrderFields holder={claim?.claimed_by_name} agent={claim?.agent_name} department={deptName(o.dept)} />
              {o.owner && <span>Owner · {o.owner}</span>}
              {!!o.waits_for?.length && <span className="co-warning">Waiting for {o.waits_for.join(', ')}</span>}
              {!claim && <button className="btn sm" disabled={o.checkout_blocked || !!busyClaimKey}
                onClick={()=>quickCheckout(o.id,o.dept)}><Lock size={12}/>Check Out</button>}
              {review && <button className="btn sm" onClick={()=>onOpenReview(review)}>Review <ArrowRight size={12}/></button>}
            </div>}
          </WorkOrderCard>
        })}
      </div>

      <div className="section-head">
        <h2>Department Backlogs</h2>
        <span className="subcount">Expand to inspect individual items</span>
        <button className="right" onClick={() => setExpandAllBacklogs((e) => !e)}>
          {expandAllBacklogs ? 'Collapse all' : 'Expand all'}
        </button>
      </div>
      <div className="panel" style={{ marginBottom: 26 }}>
        {deptEntries.map(([depId, d]) =>
          d.backlog_html ? (
            <details className="backlog-details" key={`${depId}-${expandAllBacklogs}`} open={expandAllBacklogs}>
              <summary>
                {deptName(depId)}{' '}
                <span className="muted mono" style={{ fontWeight: 400, marginLeft: 8 }}>
                  {d.open} open / {d.total} total
                </span>
              </summary>
              <div className="md-body" style={{ marginTop: 8, overflowX: 'auto' }} dangerouslySetInnerHTML={{ __html: sanitizeHtml(d.backlog_html) }} />
            </details>
          ) : null,
        )}
      </div>

      <div className="section-head">
        <h2>Your Tickets</h2>
        <span className="subcount mono">{data.tickets.length}</span>
        <button className="right" onClick={onNewTicket}>
          <Plus size={13} /> New Ticket
        </button>
      </div>
      <div className="panel" style={{ marginBottom: 26, overflowX: 'auto' }}>
        {data.tickets.length === 0 ? (
          <div style={{ padding: 20 }} className="muted">No tickets filed yet.</div>
        ) : (
          <table className="table">
            <thead>
              <tr>
                <th>Ticket</th>
                <th>Title</th>
                <th>Area</th>
                <th>Priority</th>
                <th>Status</th>
                <th>Filed As</th>
              </tr>
            </thead>
            <tbody>
              {data.tickets.map((t) => (
                <tr key={t.id}>
                  <td className="mono">{t.id}</td>
                  <td>
                    {t.title}
                    <div className="row-meta" style={{ marginTop: 3 }}>
                      {t.author_name && (
                        <span className="pill">Submitted by {t.author_name}</span>
                      )}
                      <span className="muted" style={{ fontSize: 11 }}>{formatRelativeTime(t.created_at)}</span>
                    </div>
                  </td>
                  <td>{t.area}</td>
                  <td><span className={`pill ${t.priority === 'now' ? 'red' : ''}`}>{t.priority}</span></td>
                  <td>
                    <span className={`pill ${t.advisory && !t.forwarded_at ? 'amber' : statusPillClass(t.status)}`}>
                      {t.advisory && !t.forwarded_at ? 'needs review' : t.status}
                    </span>
                    <TicketAssignment ticket={t} onAssigned={reload} />
                  </td>
                  <td className="mono">{t.filed_as || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {data.roadmap_html && (
        <>
          <div className="section-head">
            <h2>The Plan (ROADMAP.md)</h2>
          </div>
          <div className="panel" style={{ padding: '16px 20px' }}>
            <div className="md-body" dangerouslySetInnerHTML={{ __html: sanitizeHtml(data.roadmap_html) }} />
          </div>
        </>
      )}
    </>
  )
}
