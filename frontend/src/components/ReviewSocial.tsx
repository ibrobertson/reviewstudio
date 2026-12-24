import { useEffect, useRef, useState } from 'react'
import { Eye, RefreshCw } from 'lucide-react'
import { req, studioDate } from '../api'
import type { HubReaction } from '../types'
import { errorMessage } from '../utils'
import { ReactionBar } from './ReactionBar'

type Engagement = {
  seen_by: { display_name: string; username: string; first_seen: string }[] | null
  can_react: boolean
  reactions: HubReaction[]
}

export function ReviewSocial({ reviewId }: { reviewId: string }) {
  const base = '/api/reviews/' + encodeURIComponent(reviewId)
  const [data, setData] = useState<Engagement>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const sequence = useRef(0)
  useEffect(() => {
    const load = async () => {
      if (document.visibilityState !== 'visible') return
      const seq = ++sequence.current
      try {
        const res = await req<Engagement>(base + '/opened', { method: 'POST' })
        if (seq === sequence.current) {
          setData(res)
          setError('')
        }
      } catch (e) {
        if (seq === sequence.current) {
          setData(undefined)
          setError(errorMessage(e, 'Could not load review activity.'))
        }
      }
    }
    load()
    document.addEventListener('visibilitychange', load)
    return () => {
      ++sequence.current
      document.removeEventListener('visibilitychange', load)
    }
  }, [base, refresh])

  const react = async (emoji: string | null) => {
    if (busy) return
    setBusy(true)
    setError('')
    try {
      const res = await req<Pick<Engagement,'reactions'>>(base + '/reaction', {
        method: 'PUT', body: JSON.stringify({emoji}),
      })
      setData(old => old && { ...old, ...res })
    } catch (e) { setError(errorMessage(e, 'Could not update your reaction.')) }
    finally { setBusy(false) }
  }

  if (!error && !data?.can_react && !data?.reactions.length && !data?.seen_by) return null
  return <section className="review-social" aria-label="Review activity">
    {data?.can_react ? <ReactionBar label="React" reactions={data.reactions} onReact={react} busy={busy} />
      : data?.reactions.map(r => <span key={r.emoji}>{r.emoji} {r.count}</span>)}
    {data?.seen_by && <details>
      <summary><Eye size={15} /> Seen by {data.seen_by.length}</summary>
      <div className="seen-list">
        <span className="muted">First opens by people who chose to share them with you.</span>
        {data.seen_by.map(person => <div key={person.username}>
          <strong>{person.display_name || person.username} (@{person.username})</strong>
          <time dateTime={person.first_seen}>{studioDate(person.first_seen).toLocaleString()}</time>
        </div>)}
      </div>
    </details>}
    {error && <span role="alert" className="error">{error}</span>}
    {(data?.seen_by || error) && <button className="btn ghost sm" title="Refresh review activity"
      aria-label="Refresh review activity" disabled={busy} onClick={() => setRefresh(n => n+1)}>
      <RefreshCw size={13} /></button>}
  </section>
}
