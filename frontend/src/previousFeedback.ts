import type { FeedbackEntry } from './types'

// History is newest first. A later guest comment must not mask the director's decision.
export function previousFeedback(history: readonly FeedbackEntry[]) {
  return history.find((entry) => !entry.advisory) ?? history.at(0)
}
