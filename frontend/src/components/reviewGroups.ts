import type { ReviewSummary } from '../types'

export const orderId = (r: Pick<ReviewSummary, 'work_order'>) => {
  const match = /^WO[-_ ]?(\d+)$/i.exec(r.work_order?.trim())
  return match ? 'WO-' + match[1].replace(/^0+(?=\d)/, '').padStart(3, '0') : ''
}

// Resolve explicit work order fields only. A title, a thread or a legacy department code is not an ID.
export function orderRoute(project: string, work_order: string) {
  const id = orderId({ work_order })
  if (!id || !project || project === 'all') return null
  return { id, href: '/?' + new URLSearchParams({ project, view: 'production', wo: id }) }
}

// Production uses the visible library, independent of filters in All Reviews.
export function historyByOrder(reviews: ReviewSummary[], project: string) {
  const history = new Map<string, ReviewSummary[]>()
  for (const review of reviews) {
    if (review.project_slug !== project) continue
    const wo = orderId(review)
    if (!wo) continue
    if (!history.has(wo)) history.set(wo, [])
    history.get(wo)!.push(review)
  }
  return history
}

export type ReviewGroup = {
  lead: ReviewSummary
  matches: ReviewSummary[]
  rounds: ReviewSummary[]
  related: ReviewSummary[]
}

export function groupReviews(reviews: ReviewSummary[], matches: (r: ReviewSummary) => boolean) {
  // The API returns newest first. Apply all filters to one submission, then retain
  // its visible history. Thread links provide context only, never WO membership.
  const groups = new Map<string, ReviewGroup>()
  const threads = new Map<string, ReviewSummary[]>()
  const individual: ReviewGroup[] = []
  const unlinked: ReviewGroup[] = []
  const key = (r: ReviewSummary, id: string) => JSON.stringify([r.project_slug, id])
  for (const review of reviews) {
    if (review.thread_key) {
      const thread = key(review, review.thread_key)
      if (!threads.has(thread)) threads.set(thread, [])
      threads.get(thread)!.push(review)
    }
    if (!matches(review)) continue
    const card = { lead: review, matches: [review], rounds: [review], related: [] }
    individual.push(card)
    const wo = orderId(review)
    if (!wo) unlinked.push(card)
    else {
      const id = key(review, wo)
      const group = groups.get(id)
      if (group) group.matches.push(review)
      else groups.set(id, { lead: review, matches: [review], rounds: [], related: [] })
    }
  }
  for (const r of reviews) {
    const group = groups.get(key(r, orderId(r)))
    if (group) group.rounds.push(r)
  }
  for (const group of groups.values()) {
    const { lead, rounds } = group
    const keys = new Set(rounds.map(r => r.thread_key).filter(Boolean))
    group.related = Array.from(keys).flatMap(k => threads.get(key(lead, k)) || [])
      .filter(r => orderId(r) !== orderId(lead))
      .sort((a, b) => b.created_at.localeCompare(a.created_at))
  }
  return { orders: [...groups.values()], individual, unlinked }
}
