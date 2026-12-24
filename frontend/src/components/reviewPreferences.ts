import type { ReviewSummary } from '../types'

export type LibraryPreferences = {
  statusFilter: string
  department: string
  savedReviews: boolean
  agentFilter: string
  holderFilter: string
  hideSuperseded: boolean
  reviewMode: 'orders' | 'individual' | 'unlinked'
  libraryLayout: 'cards' | 'grid' | 'list'
  sortBy: 'newest' | 'attention' | 'updated' | 'work_order' | 'redlines' | 'holder'
}

export const defaults: LibraryPreferences = {
  statusFilter: 'all', department: '', savedReviews: false, agentFilter: '', holderFilter: '',
  hideSuperseded: false, reviewMode: 'orders', libraryLayout: 'cards', sortBy: 'newest',
}

function read(key: string) {
  try { return key ? JSON.parse(localStorage.getItem(key) || 'null') : null }
  catch { return null }
}

function write(key: string, value: unknown) {
  try { if (key) localStorage.setItem(key, JSON.stringify(value)) }
  catch { /* Private browsing and disabled storage still allow in-memory filters. */ }
}

export function loadPreferences(key: string): LibraryPreferences {
  const p = read(key)
  if (!p || typeof p !== 'object') return defaults
  return {
    statusFilter: ['all', 'needs_review', 'pow_wow', 'changes_requested', 'answered', 'approved', 'superseded'].includes(p.statusFilter) ? p.statusFilter : 'all',
    department: typeof p.department === 'string' ? p.department : '',
    savedReviews: p.savedReviews === true,
    agentFilter: typeof p.agentFilter === 'string' ? p.agentFilter : '',
    holderFilter: typeof p.holderFilter === 'string' && /^(mine|held|free|\d+)$/.test(p.holderFilter) ? p.holderFilter : '',
    hideSuperseded: p.hideSuperseded === true,
    reviewMode: ['orders', 'individual', 'unlinked'].includes(p.reviewMode) ? p.reviewMode : 'orders',
    libraryLayout: ['cards', 'grid', 'list'].includes(p.libraryLayout) ? p.libraryLayout : 'cards',
    sortBy: ['newest', 'attention', 'updated', 'work_order', 'redlines', 'holder'].includes(p.sortBy) ? p.sortBy : 'newest',
  }
}

export function savePreferences(key: string, preferences: LibraryPreferences) {
  write(key, preferences)
}

function historyIds(key: string): string[] {
  const ids = read(key)
  return Array.isArray(ids) ? ids.filter(id => typeof id === 'string').slice(0, 40) : []
}

export function recordReview(user: number | null | undefined, id: string) {
  if (!user) return
  const key = 'reviewstudio.recent.' + user
  write(key, [id, ...historyIds(key).filter(item => item !== id)].slice(0, 40))
}

// Resolve titles only from the current, permission-filtered workspace.
export function recentReviews(user: number, reviews: ReviewSummary[]) {
  const visible = new Map(reviews.map(r => [r.id, r]))
  return historyIds('reviewstudio.recent.' + user).flatMap(id => visible.get(id) || []).slice(0, 5)
}
