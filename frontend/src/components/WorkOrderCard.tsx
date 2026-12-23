import { ActionRow, OrderLink } from './OrderLink'
import type { OrderCard } from '../types'
import { workStatus } from './workStatus'
import { useState, type ReactNode } from 'react'
import { Bot, ChevronRight, Copy, Layers, UserRound } from 'lucide-react'
import { orderRoute } from './reviewGroups'
import { copyTextToClipboard } from '../utils'
import './checkout.css'

type Heading = {
  project?: string
  id: string
  title: string
  card?: OrderCard | null
  position?: string
  status?: ReactNode
  meta?: ReactNode
  stamp?: ReactNode
  subtitle?: string
  label?: string
  expanded?: boolean
  onClick: () => void
}

// The server projects one card per work order. The surrounding view owns its actions and detail.
export function WorkOrderHeading({project, id, title, status, meta, stamp, subtitle, expanded, onClick, label,
  card, position}: Heading) {
  const badge = workStatus(card?.status)
  const action = expanded === undefined ? 'Open ' : expanded ? 'Collapse ' : 'Expand '
  return <ActionRow className="co-heading" label={label || action + id + ' · ' + title}
    expanded={expanded} onClick={onClick}>
    <span className="co-id"><ChevronRight size={17} /><OrderLink wo={id} project={project} /></span>
    {expanded && stamp}
    <strong className="co-title">{title}{expanded && subtitle && <small>{subtitle}</small>}</strong>
    <span className="co-badge">{card
      ? <span className={'co-status '+badge.tone}><badge.icon size={14}/>{badge.label}{position}</span>
      : status}</span>
    {!expanded && <span className="co-sub">
      {card && <WorkOrderFields holder={card.holder} agent={card.agent} department={card.department} />}
      {meta}
    </span>}
  </ActionRow>
}

export function WorkOrderCard({ children, production, summary, ...heading }: Heading & {
  production?: boolean
  summary?: string[]
  children?: ReactNode
}) {
  const mode = heading.expanded ? 'expanded' : 'compact'
  const id = heading.card?.id || heading.id
  const title = heading.card?.title || heading.title
  const [copied, setCopied] = useState('')
  const route = orderRoute(heading.project || '', id)
  const copy = async () => {
    const c = heading.card
    const text = [
      title && title !== id ? id + ' · ' + title : id,
      c && 'Status · ' + workStatus(c.status).label,
      c?.department && 'Department · ' + c.department,
      c?.holder && 'Checked out by · ' + c.holder,
      c?.agent && 'Agent · ' + c.agent,
      ...(summary || []),
      route && window.location.origin + route.href,
    ].filter(Boolean).join('\n')
    setCopied(await copyTextToClipboard(text) ? 'Copied' : 'Copy failed')
    window.setTimeout(() => setCopied(''), 2000)
  }
  return <article className={'checkout-card work-order ' + mode + (production ? ' production-order' : '')}
    data-wo={id} data-status={heading.card?.status} aria-label={id + ' · ' + title}>
    <WorkOrderHeading {...heading} id={id} title={title} />
    {heading.expanded && route && <button type="button" className="btn sm ghost copy-order"
      onClick={copy}><Copy size={13}/>{copied || 'Copy summary'}</button>}
    {children}
  </article>
}

export function WorkOrderFields({ holder, agent, department }: {
  holder?: string
  agent?: string
  department: string
}) {
  return <span className="co-fields">
    <span><small>Checked out by</small><span><UserRound size={15}/>{holder || 'Not Checked Out'}</span></span>
    {agent && <span><small>Agent</small><span><Bot size={15}/>{agent}</span></span>}
    <span><small>Department</small><span><Layers size={15}/>{department}</span></span>
  </span>
}
