import { useState, type ReactNode } from 'react'
import { Bookmark, Box, FileText, Film, Image as ImageIcon, Music, Play } from 'lucide-react'
import { formatRelativeTime, formatStatusLabel, statusPillClass } from '../api'
import type { ReviewSummary } from '../types'
import { agentLabel } from './CheckoutCard'
import { ActionRow, OrderLink } from './OrderLink'
import { Timestamp } from './Timestamp'
import { WorkOrderCard, WorkOrderFields } from './WorkOrderCard'
import { orderId, type ReviewGroup } from './reviewGroups'
import type { LibraryPreferences } from './reviewPreferences'
import './reviewOrders.css'

type LibraryProps = {
  open: (id: string) => void
  deptName: (id: string) => string
  allGames: boolean
}

export function MediaPlaceholderIcon({ r }: { r: ReviewSummary }) {
  if (r.thumb_kind === 'video' || r.media_kinds.includes('video')) return <Film size={20} />
  if (r.media_kinds.includes('audio')) return <Music size={20} />
  if (r.media_kinds.includes('model3d')) return <Box size={20} />
  if (r.media_count === 0 && r.attachment_count > 0) return <FileText size={20} />
  return <ImageIcon size={20} />
}

function Thumbnail({ review }: { review: ReviewSummary }) {
  const [failed, setFailed] = useState('')
  const url = review.thumb_url
  const video = review.thumb_kind === 'video'
  return <div className="gallery-thumb">
    {!url || failed === url ? (
      <div className="empty-thumb"><MediaPlaceholderIcon r={review} /></div>
    ) : <>
      {video && !url.includes('/thumb')
        ? <video src={url} muted playsInline preload="metadata" onError={() => setFailed(url)} />
        : <img src={url} alt="" loading="lazy" onError={() => setFailed(url)} />}
      {video && <span className="review-play" aria-label="Video"><Play size={16} fill="currentColor" /></span>}
    </>}
  </div>
}

function count(n: number, noun: string) {
  return n + ' ' + noun + (n === 1 ? '' : 's')
}

export function ReviewPreview({ review: r, open, deptName, showOrder, allGames, children }: LibraryProps & {
  review: ReviewSummary
  showOrder?: boolean
  children?: ReactNode
}) {
  const feedback = r.latest_feedback
  const answer = feedback?.answers.find(a => a.answer || a.comment)
  const reply = feedback?.general_comment || answer?.comment || answer?.answer
  const question = r.questions[0]?.q
  // Native deliveries often carry the exact parent title. Lead with the actual decision instead.
  const repeated = !showOrder && r.title === (r.card?.title || r.work_order_title)
  const title = repeated ? question || r.round_label || r.note.split('\n')[0] || r.title : r.title
  const label = [r.round_label !== title && r.round_label, title, formatStatusLabel(r.status)].filter(Boolean).join(' · ')
  return <ActionRow className="gallery-card" label={'Open ' + label} onClick={() => open(r.id)}>
    <Thumbnail review={r} />
    <div className="gallery-copy">
      <div className="row-meta">
        <span className={'pill ' + statusPillClass(r.status)}>{formatStatusLabel(r.status)}</span>
        {allGames && <b>{r.project_slug}</b>}
        {showOrder && r.work_order && <OrderLink wo={r.work_order} project={r.project_slug} />}
        {r.is_study && <span>Direction</span>}
        {r.round_label && r.round_label !== title && <b>{r.round_label}</b>}
        {r.waiting_on && <span className="pill amber">Waiting on @{r.waiting_on}</span>}
        {r.bookmarked && <Bookmark size={14} aria-label="Saved" fill="currentColor" />}
        <Timestamp iso={r.created_at} />
      </div>
      <h3>{title}</h3>
      {question && question !== title && <p className="gallery-question">{question}</p>}
      {r.note && r.note !== title && r.note !== question && <p className="gallery-note">{r.note}</p>}
      {(reply || r.answered_by_name) && <p className="gallery-response">
        <b>{feedback?.author_name || r.answered_by_name || 'Feedback'}</b>
        {reply && ' · ' + reply}
      </p>}
      <div className="row-meta gallery-stats">
        {[deptName(r.dept), r.agent, count(r.media_count, 'file'), r.question_count && count(r.question_count, 'question'),
          r.redline_count && count(r.redline_count, 'redline')].filter(Boolean).join(' · ')}
      </div>
      {children}
    </div>
  </ActionRow>
}

export function ReviewOrderCard({ group, layout, checkout, team, ...props }: LibraryProps & {
  group: ReviewGroup
  layout: LibraryPreferences['libraryLayout']
  checkout: ReactNode
  team: boolean
}) {
  const [expanded, toggle] = useState(true)
  const { lead, matches, rounds, related } = group
  const id = orderId(lead)
  const card = lead.card
  const claim = lead.active_claim
  const title = card?.title || lead.work_order_title || 'Untitled work order'
  const total = count(rounds.length, 'review')
  const stamp = <span className="co-time">
    {props.allGames && lead.project_slug + ' · '}
    {matches.length === rounds.length ? total : matches.length + ' of ' + total} · {formatRelativeTime(lead.created_at)}
  </span>
  const fields = team ? <WorkOrderFields holder={card?.holder || claim?.claimed_by_name}
    agent={card?.agent || (claim ? agentLabel(claim) : undefined)}
    department={card?.department || props.deptName(lead.work_order_dept || lead.dept)} /> : null
  const collection = (items: ReviewSummary[], showOrder = false) =>
    <div className={'review-collection ' + layout}>
      {items.map(review => <ReviewPreview key={review.id} review={review} showOrder={showOrder}
        {...props} allGames={false} />)}
    </div>
  const matching = new Set(matches.map(r => r.id))
  const rest = rounds.filter(r => !matching.has(r.id))
  return <WorkOrderCard card={card} project={lead.project_slug} id={id} title={title}
    expanded={expanded} onClick={() => toggle(!expanded)} stamp={stamp}
    meta={<>{!card && fields}{stamp}</>} summary={[total, lead.note]}>
    {expanded && <>
      {fields}
      {checkout}
      {collection(matches)}
      {!!rest.length && <details>
        <summary>{count(rest.length, 'review')} outside current filters</summary>
        {collection(rest)}
      </details>}
      {!!related.length && <details>
        <summary>Related thread · {count(related.length, 'review')} outside this order</summary>
        {collection(related, true)}
      </details>}
    </>}
  </WorkOrderCard>
}
