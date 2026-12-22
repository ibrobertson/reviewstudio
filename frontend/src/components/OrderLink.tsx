import { createContext, useContext, type ReactNode } from 'react'
import { orderRoute } from './reviewGroups'

type Navigation = {
  project: string
  canVisit: (project: string) => boolean
  visit: (project: string, wo: string) => void
}

export const OrderNavigation = createContext<Navigation | null>(null)

export function OrderLink({ wo, project, beforeVisit }: {
  wo: string
  project?: string
  beforeVisit?: (visit: () => void) => void
}) {
  const nav = useContext(OrderNavigation)
  const game = project || nav?.project || ''
  const route = orderRoute(game, wo)
  if (!nav || !route || !nav.canVisit(game)) return <>{wo}</>
  const { id, href } = route
  return <a className="order-link" href={href} title={'Open ' + id + ' in Production'}
    onKeyDown={e => e.stopPropagation()}
    onClick={e => {
      e.stopPropagation()
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || e.button !== 0) return
      e.preventDefault()
      const go = () => nav.visit(game, id)
      if (beforeVisit) beforeVisit(go)
      else go()
    }}>{id}</a>
}

// The row action and the work order link are separate keyboard targets.
export function ActionRow({ className, label, onClick, expanded, children }: {
  className: string
  label: string
  onClick: () => void
  expanded?: boolean
  children: ReactNode
}) {
  return <div className={className + ' order-action-row'}>
    <button className="order-row-target" type="button" aria-label={label} aria-expanded={expanded} onClick={onClick} />
    {children}
  </div>
}
