import { ActionRow, OrderLink } from './OrderLink'
import type { ReactNode } from 'react'
import { Bot, ChevronRight, Layers, UserRound } from 'lucide-react'
import './checkout.css'

type Heading = {
  project?: string
  id: string
  title: string
  status: ReactNode
  meta: ReactNode
  stamp?: ReactNode
  subtitle?: string
  label?: string
  expanded?: boolean
  onClick: () => void
}

// Roadmap links open Production directly. The other views expand in place.
// Keep the tree's branch control and the checkout menu outside the heading button.
export function WorkOrderHeading({ project, id, title, status, meta, stamp, subtitle, expanded, onClick, label,
  variant = 'card' }: Heading & { variant?: 'card' | 'production' | 'roadmap' }) {
  const roadmap = variant === 'roadmap'
  const [heading, identity, name, badge, sub] = {
    card: ['co-heading', 'co-id', 'co-title', 'co-badge', 'co-sub'],
    production: ['summary', 'identity', 'title', 'status', 'sub'],
    roadmap: ['wo-link', 'wo-key', '', 'wo-stage', 'wo-meta'],
  }[variant]
  return (
    <ActionRow className={heading} label={label || (expanded ? 'Collapse ' : 'Expand ') + id + ' · ' + title}
      expanded={expanded} onClick={onClick}>
      <span className={identity}>{!roadmap && <ChevronRight size={17} />}<OrderLink wo={id} project={project} /></span>
      {expanded && stamp}
      <strong className={name}>{title}{expanded && subtitle && <small>{subtitle}</small>}</strong>
      {!expanded && roadmap && <span className={sub}>{meta}</span>}
      <span className={badge}>{status}{roadmap && <ChevronRight size={16} />}</span>
      {!expanded && !roadmap && <span className={sub}>{meta}</span>}
    </ActionRow>
  )
}

export function WorkOrderCard({ children, production, ...heading }: Heading & {
  production?: boolean
  children: ReactNode
}) {
  const mode = heading.expanded ? 'expanded' : 'compact'
  return (
    <article className={production ? mode : 'checkout-card ' + mode}
      data-wo={heading.id} aria-label={heading.id + ' · ' + heading.title}>
      <WorkOrderHeading {...heading} variant={production ? 'production' : 'card'} />
      {children}
    </article>
  )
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
