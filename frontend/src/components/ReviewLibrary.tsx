import { useEffect, useState } from 'react'
import type { ReviewSummary } from '../types'
import { defaults, loadPreferences, recentReviews, savePreferences, type LibraryPreferences } from './reviewPreferences'

export function useReviewLibrary(user: number | null | undefined, project: string) {
  const key = user && project ? 'reviewstudio.library.' + user + '.' + project : ''
  const [state, setState] = useState(() => ({ key, filters: loadPreferences(key), search: '' }))
  if (key !== state.key) setState({ key, filters: loadPreferences(key), search: '' })
  useEffect(() => {
    if (key && key === state.key) savePreferences(key, state.filters)
  }, [key, state.key, state.filters])
  return {
    filters: state.filters, search: state.search,
    setSearch: (search: string) => setState(s => ({ ...s, search })),
    change: (patch: Partial<LibraryPreferences>) =>
      setState(s => ({ ...s, filters: { ...s.filters, ...patch } })),
    reset: (patch: Partial<LibraryPreferences> = {}) =>
      setState({ key, filters: { ...defaults, ...patch }, search: '' }),
  }
}

export function RecentlyViewed({ user, reviews, open }: {
  user: number
  reviews: ReviewSummary[]
  open: (id: string) => void
}) {
  const recent = recentReviews(user, reviews)
  if (!recent.length) return null
  return <details className="recent-library">
    <summary>Recently viewed <span className="muted">{recent.length}</span></summary>
    {recent.map(r => <button key={r.id} onClick={() => open(r.id)}>
      <span>{r.title}</span>
      <span className="mono muted">{r.work_order || r.dept}</span>
    </button>)}
  </details>
}
