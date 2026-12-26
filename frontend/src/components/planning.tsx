import type { FeedbackRoute } from './feedback'
import type { DocumentEntry } from './DocumentLibrary'
import { Bot, UserRound, UserRoundCheck } from 'lucide-react'
import { workStatus, workStatuses } from './workStatus'
import type { ClaimItem } from '../types'
import { agentLabel } from './CheckoutCard'
import './planning.css'

type Reply = FeedbackRoute & {
  assigned_agent?: string
  assigned_key_id?: number | null
  id: number
  review_id: string
  decision: string
  comment: string
  author: string
  created_at: string
  collected_at: string | null
  answers: { answer?: string }[]
}
export type Order = {
  card: import('../types').OrderCard
  display_status: string
  result_count: number
  integration_holds?: string[]
  claims: ClaimItem[]
  wo: string
  title: string
  dept: string
  owner: string
  milestone: string
  git_status: string
  stage: string
  category: 'director' | 'internal' | 'queue' | 'done'
  next_actor: string
  next_step: string
  since: string
  worker_state: string
  worker_note: string
  version: number
  source: string
  branch: string
  revision: string
  findings: string[]
  review: {
    linked: string
    live: { id: string; status: string; round_label: string; is_study?: boolean }[]
    rounds: number
    stale_link: boolean
  }
  pending_replies: Reply[]
  later_answers: Reply[]
  handoff: {
    branch: string
    revision: string
    next_step: string
    incomplete_checks: string[]
    interruption: string
    worker_run: { id: number; client: string; state: string; last_progress_at: string } | null
    latest_reply: Reply | null
  }
}
export type Request = {
  id: number
  client: string
  holder_key_id: number | null
  max_workers: number
  duration_minutes: number
  reason: string
  requested_by_name: string
  created_at: string
  scope: string[]
}
export type Session = {
  recovery?: {
    computer: string
    phase: 'starting' | 'working' | 'waiting' | 'recovering' | 'blocked' | 'quota' | 'disconnected' | 'idle'
    reason: string
    attempt: number
    retry_at: string | null
    last_result: string
    last_result_at: string | null
    updated_at: string
    locations: Record<string, { worktree: string; revision: string; branch: string; dirty: boolean }>
  } | null
  occupied_workers: number
  contact_lost: boolean
  id: number
  fence: number
  client: string
  holder_key_id: number
  acquired_at: string
  heartbeat_at: string
  expires_at: string
  expired: boolean
  grant_id: number
  scope: string[]
  max_workers: number
}
export type Snapshot = {
  idle_pool?: {
    enabled: boolean
    warning_minutes: number
    return_minutes: number
    items: {
      wo: string
      claim_id: number
      state: 'held' | 'warning' | 'returned' | 'return_due'
      alert: string
      machine?: string
      worktree?: string
      branch: string
      revision?: string
      verified_revision?: string
      verified_at?: string
      dirty?: number
      deadline?: string
      recorded_at?: string
      reason: string
    }[]
  } | null
  department_requests?: import('./DepartmentRequests').DepartmentRequest[]
  can_author_orders: boolean
  departments: { id: string; name: string }[]
  status_owner?: 'git' | 'reviewstudio'
  sources: { imported_orders: number; import_commit: string; board_updated_at: string }
  generated_at: string
  cursor: number
  authorization: {
    mode: string
    session: Session | null
    sessions?: Session[]
    pending_requests: Request[]
    grants: {
      id: number
      client: string
      holder_key_id: number
      max_workers: number
      expires_at: string
      scope: string[]
    }[]
    last_handoff: { recovery?: Session['recovery']; client: string; ended_at: string; reason: string; summary?: string; next_steps?: string[] } | null
    answer_runners: Snapshot['capacity']['runners']
  }
  capacity: {
    runners: {
      key_id: number
      name: string
      client: string
      mode: string
      effective_mode?: string
      online: boolean
      busy: boolean
      quota_until?: number
      last_seen: string
    }[]
    online: number
    busy: number
    free: number
  }
  counts: Record<string, number>
  director_queue: {
    review_id: string
    title: string
    wo: string
    kind: 'decision' | 'preview'
    questions: number
    since: string
  }[]
  orders: Order[]
  unlinked_pending_replies: Reply[]
  conflicts: { id: number; wo: string; kind: string; detail: string; created_at: string }[]
}

type Counts = { total: number; done: number; open: number }
export type Target = {
  supporting: boolean
  work_orders: Counts
  item_id: string
  milestone_id: string
  kind: 'feature' | 'milestone'
  title: string
  state: 'proposed' | 'confirmed' | 'retired'
  position: number
  revision: number
  outcome_md: string
  criteria: string[]
  decision: 'accepted' | 'changes_requested' | 'reopened' | null
  decision_version: number
  evidence_md: string | null
  check_evidence: Record<string, string>
}
export type Link = {
  feature_id: string
  milestone_id: string
  wo: string
  state: 'confirmed' | 'proposed' | 'removed'
  version: number
}
export type Dependency = {
  waiting_wo: string
  prerequisite_wo: string
  state: string
  version: number
  reason_md: string
}
export type Plan = {
  documents: DocumentEntry[]
  coverage: { all: Counts; assigned: Counts; unassigned: string[] }
  project: string
  production: Snapshot
  priority: { current_milestone: string | null; priority_md: string; revision: number } | null
  items: Target[]
  links: Link[]
  dependencies: Dependency[]
}
export type Focus =
  | { feature: Target; wo?: string; tree?: boolean }
  | { feature?: undefined; wo: string; tree?: false }
export const targetKey = (t: Target) => t.milestone_id + '-' + t.item_id
export const stamp = (value?: string | null) =>
  value
    ? new Date(value).toLocaleString(undefined, {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit',
      })
    : '—'
export const stages = workStatuses

export function status(o: Order) {
  return workStatus(o.card.status)
}

export function Ownership({ o }: { o: Order }) {
  if (!o.claims.length)
    return (
      <span className="ownership vacant">
        <UserRound size={14} />
        Not Checked Out
      </span>
    )
  return (
    <>
      {o.claims.map((c) => (
        <span className="ownership held" key={c.id}>
          <span className="person">
            <UserRoundCheck size={15} />
            <b>{c.claimed_by_name || c.claimed_by_username || 'Unknown holder'}</b>
          </span>
          <span className="agent">
            <Bot size={15} />
            {agentLabel(c)}
          </span>
        </span>
      ))}
    </>
  )
}

export function toggle(set: Set<string>, key: string) {
  const next = new Set(set)
  if (next.has(key)) next.delete(key)
  else next.add(key)
  return next
}

export function indexPlan(plan: Plan) {
  const departments = new Map(plan.production.departments.map((d) => [d.id, d.name]))
  const dept = (o: Order) => departments.get(o.dept) || o.dept || 'Unassigned'
  const rank = Object.keys(stages)
  const orders = plan.production.orders
    .map((o) => ({ ...o, title: o.title.replace(/^·\s*/, '') }))
    .sort(
      (a, b) =>
        rank.indexOf(a.card.status) - rank.indexOf(b.card.status) ||
        b.pending_replies.length - a.pending_replies.length ||
        (a.since || '').localeCompare(b.since || '') ||
        a.wo.localeCompare(b.wo, undefined, { numeric: true }),
    )
  const byId = new Map(orders.map((o) => [o.wo, o]))
  const edges = plan.dependencies.filter(
    (d) => d.state === 'confirmed' && byId.has(d.waiting_wo) && byId.has(d.prerequisite_wo),
  )
  const children = new Map<string, string[]>(),
    parents = new Map<string, string[]>()
  for (const { waiting_wo: a, prerequisite_wo: b } of edges) {
    children.set(a, [...(children.get(a) || []), b])
    parents.set(b, [...(parents.get(b) || []), a])
  }
  const roots = [...children.keys()].filter((id) => !parents.has(id))
  // Search each node once even when several branches converge on a shared prerequisite.
  function family(id: string) {
    const seen = new Set([id])
    for (const wo of seen) children.get(wo)?.forEach((child) => seen.add(child))
    return seen
  }
  const items = plan.items.filter((t) => t.state !== 'retired')
  const features = items.filter((t) => t.kind === 'feature')
  const links = (t: Target) =>
    plan.links.filter((l) => l.state !== 'removed' && l.feature_id === t.item_id && l.milestone_id === t.milestone_id)
  return { plan, orders, byId, dept, edges, children, parents, roots, family, items, features, links }
}
export type Index = ReturnType<typeof indexPlan>
