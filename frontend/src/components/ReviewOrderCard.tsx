import { ActionRow, OrderLink } from './OrderLink'
import { useState, type ReactNode } from 'react'
import { ChevronRight, FileText } from 'lucide-react'
import { formatRelativeTime, formatStatusLabel, statusPillClass } from '../api'
import type { ReviewSummary } from '../types'
import { agentLabel } from './CheckoutCard'
import { WorkOrderCard, WorkOrderFields } from './WorkOrderCard'
import { orderId, type ReviewGroup } from './reviewGroups'
import { workStatus } from './workStatus'
import './reviewOrders.css'

export function ReviewOrderCard({ group, open, deptName, checkout, grouped, allGames, team }: {
  group: ReviewGroup
  open: (id: string) => void
  deptName: (id: string) => string
  checkout: ReactNode
  grouped: boolean
  allGames: boolean
  team: boolean
}) {
  const [expanded, toggle] = useState(false)
  const { lead, rounds, related } = group
  const id = orderId(lead) || lead.work_order || 'Review'
  const title = lead.work_order_title || (grouped ? rounds.at(-1)!.title : lead.title)
  const claim = lead.active_claim
  const verdict = lead.card && workStatus(lead.card.status).label !== formatStatusLabel(lead.status)
    ? 'Review · ' + formatStatusLabel(lead.status) : ''
  const history = (r: ReviewSummary) => (
    <ActionRow key={r.id} label={'Open ' + r.title + ' · ' + r.round_label} className="review-round" onClick={() => open(r.id)}>
      <span>
        <small>
          {orderId(r) !== orderId(lead) && <b className="mono">{r.work_order ? <OrderLink wo={r.work_order} project={r.project_slug} /> : 'No WO'} · </b>}
          {r.round_label || 'Review'} · {deptName(r.dept)} · {new Date(r.created_at).toLocaleString()}
        </small>
        <strong>{r.title}</strong>
        {r.waiting_on && <span className="pill amber">Waiting on @{r.waiting_on}</span>}
        {r.note && <span className="round-note">{r.note}</span>}
      </span>
      <span className={'pill ' + statusPillClass(r.status)}>{formatStatusLabel(r.status)}</span>
      <ChevronRight size={15} />
    </ActionRow>
  )
  const count = rounds.length + (rounds.length === 1 ? ' review' : ' reviews')
  const fields = team ? <WorkOrderFields holder={claim?.claimed_by_name} agent={claim ? agentLabel(claim) : undefined}
    department={deptName(lead.work_order_dept || lead.dept)} /> : null
  const date = <time dateTime={lead.created_at} title={new Date(lead.created_at).toLocaleString()}>
    {formatRelativeTime(lead.created_at)}</time>
  return (
    <WorkOrderCard card={lead.card} project={lead.project_slug} id={id} title={title} expanded={expanded} onClick={() => toggle(!expanded)}
      summary={[lead.title !== lead.card?.title ? lead.title : '', lead.round_label,
        'Review · ' + formatStatusLabel(lead.status), lead.note,
        window.location.origin + '/?review=' + encodeURIComponent(lead.id)]}
      stamp={<span className="co-time">{grouped && count + ' · '}{date}</span>}
      subtitle={lead.round_label}
      status={<span className={'pill ' + statusPillClass(lead.status)}>{formatStatusLabel(lead.status)}</span>}
      meta={<>
        {allGames && <b>{lead.project_slug}</b>}
        {lead.waiting_on && <span className="pill amber">Waiting on @{lead.waiting_on}</span>}
        {!lead.card && (fields || deptName(lead.dept))}
        <span>{[grouped && count, lead.round_label, verdict].filter(Boolean).join(' · ')}</span>
        <span className="co-time">{date}</span>
      </>}>
      {expanded && <>
        {fields}
        <div className="round-actions">
          <button className="btn" onClick={() => open(lead.id)}><FileText size={14} />Open review</button>
          {checkout}
          <span className="muted">{lead.media_count} files · {lead.question_count} questions · {lead.redline_count} redlines</span>
        </div>
        {rounds.map(history)}
        {related.length > 0 && <details>
          <summary>Related thread · {related.length} other {related.length === 1 ? 'review' : 'reviews'}</summary>
          {related.map(history)}
        </details>}
      </>}
    </WorkOrderCard>
  )
}
