import { useEffect, useState } from 'react'
import { Check, Link2, UserRoundCheck } from 'lucide-react'
import { req } from '../api'
import type { HubReaction } from '../types'
import { copyTextToClipboard, errorMessage } from '../utils'
import { ReactionBar } from './ReactionBar'

export function directUrl(params: Record<string, string>) {
  return window.location.origin + '/?' + new URLSearchParams(params)
}

export function DirectLink({ url, label }: { url: string; label: string }) {
  const [message, setMessage] = useState('')
  useEffect(() => {
    if (!message) return
    const timeout = window.setTimeout(() => setMessage(''), 2200)
    return () => window.clearTimeout(timeout)
  }, [message])
  return <button type="button" className="btn ghost sm" aria-label={'Copy ' + label + ' link'}
    title="Copy link · existing access required"
    onClick={async () => setMessage(await copyTextToClipboard(url) ? 'Copied' : 'Copy failed')}>
    {message === 'Copied' ? <Check size={13}/> : <Link2 size={13}/>}
    <span aria-live="polite">{message || 'Copy link'}</span>
  </button>
}

// Run after async data arrives. A previous submission can be inside a closed disclosure.
export function useJump(id: string, ready: boolean) {
  useEffect(() => {
    if (!id || !ready) return
    const el = document.getElementById(id)
    if (!el) return
    const disclosure = el.closest('details')
    if (disclosure) disclosure.open = true
    const timer = window.requestAnimationFrame(() => {
      el.classList.add('linked-target')
      el.focus({ preventScroll: true })
      el.scrollIntoView({ block: 'center', inline: 'nearest' })
    })
    return () => {
      window.cancelAnimationFrame(timer)
      el.classList.remove('linked-target')
    }
  }, [id, ready])
}

export function DiscussionActions({ kind, item, canReact, link }: {
  kind: 'feedback' | 'reply'
  item: { id: number; reactions?: HubReaction[] }
  canReact: boolean
  link?: string
}) {
  const [counts, setCounts] = useState(item.reactions || [])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => setCounts(item.reactions || []), [item.reactions, item.id])
  const react = async (emoji: string | null) => {
    setBusy(true)
    setError('')
    try {
      const data = await req<{reactions: HubReaction[]}>(`/api/discussion/${kind}/${item.id}/reaction`, {
        method: 'PUT', body: JSON.stringify({emoji}),
      })
      setCounts(data.reactions)
    } catch (e) { setError(errorMessage(e, 'Could not save your reaction.')) }
    finally { setBusy(false) }
  }
  const copy = link && <DirectLink url={link} label={kind} />
  return <div className="discussion-actions" role="group" aria-label={kind === 'feedback' ? 'Feedback actions' : 'Reply actions'}>
    {canReact ? <ReactionBar label="React" accessibleLabel={'React to ' + kind}
        reactions={counts} busy={busy} onReact={react}>{copy}</ReactionBar>
      : <div className="hub-actions">{counts.map(c => <span key={c.emoji}>{c.emoji} {c.count}</span>)}{copy}</div>}
    {error && <span role="alert" className="error">{error}</span>}
  </div>
}

type RequestInfo = {
  waiting_on: string | null
  candidates: {id: number; username: string; display_name: string}[] | null
}

export function ReviewerRequest({ reviewId, onChanged, revision }: {
  reviewId: string
  onChanged: (message: string) => void
  revision: string
}) {
  const url = '/api/reviews/' + encodeURIComponent(reviewId) + '/reviewer'
  const [info, setInfo] = useState<RequestInfo>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    req<RequestInfo>(url, {signal: controller.signal}).then(data => {
      if (!controller.signal.aborted) { setInfo(data); setError('') }
    }).catch(e => {
      if (!controller.signal.aborted) setError(errorMessage(e, 'Could not load reviewer.'))
    })
    return () => controller.abort()
  }, [url, revision])
  const update = async (id: string) => {
    setError('')
    setBusy(true)
    try {
      const result = await req<RequestInfo>(url, {
        method: 'PUT', body: JSON.stringify({ user_id: id ? Number(id) : null }),
      })
      setInfo(result)
      onChanged(id ? 'Waiting on @' + result.waiting_on : 'Review request cleared')
    } catch (e) { setError(errorMessage(e, 'Could not update reviewer.')) }
    finally { setBusy(false) }
  }
  if (!error && !info?.candidates && !info?.waiting_on) return null
  return <div className="review-request">
    {info?.waiting_on && !info.candidates && <span className="pill amber"><UserRoundCheck size={13}/> Waiting on @{info.waiting_on}</span>}
    {info?.candidates && <select aria-label="Request reviewer" disabled={busy}
      value={info.candidates.find(c => c.username === info.waiting_on)?.id ?? ''}
      onChange={e => update(e.target.value)}>
      <option value="">{info.waiting_on ? 'Clear request' : 'Request reviewer…'}</option>
      {info.candidates.map(c => <option key={c.id} value={c.id}>
        {c.username === info.waiting_on ? 'Waiting on @' + c.username : '@' + c.username + ' · ' + c.display_name}
      </option>)}
    </select>}
    {error && <span role="alert" className="error">{error}</span>}
  </div>
}
