import type { DecisionItem, ReviewSummary } from './types'
import { normReviewId } from './api'

// Older boards sent empty review IDs even for work orders with a review.
// Only consider reviews the current user can see in this particular game.
export function stuckReviewId(item: DecisionItem, reviews: ReviewSummary[]): string {
  const linked = normReviewId(item.review_id)
  const ref = item.ref_id.trim().toUpperCase()
  let best: ReviewSummary | undefined
  let score = -1
  for (const r of reviews) {
    if (r.project_slug !== item.project_slug || r.status === 'superseded') continue
    if (r.id === linked) return r.id
    if (!ref || r.work_order.trim().toUpperCase() !== ref) continue
    const priority = ['needs_review', 'pow_wow'].includes(r.status) ? 1 : 0
    if (!best || priority > score || (priority === score && r.created_at > best.created_at)) {
      best = r
      score = priority
    }
  }
  return best?.id ?? ''
}
