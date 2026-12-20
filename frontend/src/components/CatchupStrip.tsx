import { useEffect, useState } from 'react'
import { AlertTriangle, ArrowRightLeft, CheckCircle2, Clock, Inbox, MessageSquare, Sparkles, X } from 'lucide-react'
import { api } from '../api'
import type { CatchupPayload } from '../types'

function awayFor(since: string): string {
  const ms = Date.now() - new Date(since).getTime()
  if (!Number.isFinite(ms) || ms < 0) return ''
  const h = ms / 3_600_000
  if (h < 1) return 'less than an hour ago'
  if (h < 24) return `${Math.round(h)} hour${Math.round(h) === 1 ? '' : 's'} ago`
  const d = Math.round(h / 24)
  return `${d} day${d === 1 ? '' : 's'} ago`
}

function names(list: string[], total: number): string {
  if (!list.length) return ''
  const shown = list.join(', ')
  return total > list.length ? `${shown} and others` : shown
}

/** "Since your last visit": what changed on this game while you were away. */
export function CatchupStrip({ projectSlug, onOpenReview, onOpenView }: {
  projectSlug: string
  onOpenReview: (id: string) => void
  onOpenView: (view: 'reviews' | 'team' | 'tickets') => void
}) {
  const [data, setData] = useState<CatchupPayload | null>(null)

  useEffect(() => {
    let active = true
    setData(null)
    if (!projectSlug || projectSlug === 'all') return
    api.getCatchup(projectSlug)
      .then((d) => { if (active) setData(d) })
      .catch(() => { /* the strip is optional: say nothing if it can't load */ })
    return () => {
      active = false
    }
  }, [projectSlug])

  if (!data?.enabled || !data.total || !data.changes || !data.since) return null
  const c = data.changes

  const dismiss = () => {
    setData(null)
    api.dismissCatchup(projectSlug).catch(() => {})
  }

  const reviews = c.new_reviews
  const feedback = c.feedback
  const finished = c.finished
  const handed = c.handed_to_you
  const failed = c.failed_runs?.count ?? 0
  const tickets = c.new_tickets?.count ?? 0

  return (
    <div className="catchup" role="status">
      <Sparkles size={16} color="var(--blue)" style={{ marginTop: 1, flex: 'none' }} />
      <div className="catchup-body">
        <div className="catchup-title">
          Since your last visit
          <span className="muted"><Clock size={11} style={{ verticalAlign: -1 }} /> {awayFor(data.since)}</span>
        </div>
        <div className="catchup-items">
          {reviews && reviews.count > 0 && (
            <span className="catchup-item">
              <Inbox size={13} />
              {reviews.count === 1 ? (
                <button type="button" className="linkish" onClick={() => onOpenReview(reviews.items[0].id)}>
                  New review: {reviews.items[0].title}
                </button>
              ) : (
                <button type="button" className="linkish" onClick={() => onOpenView('reviews')}>
                  {reviews.count} new reviews waiting
                </button>
              )}
            </span>
          )}
          {feedback && feedback.count > 0 && (
            <span className="catchup-item">
              <MessageSquare size={13} />
              {feedback.review_id ? (
                <button type="button" className="linkish" onClick={() => onOpenReview(feedback.review_id)}>
                  Feedback from {names(feedback.authors, feedback.authors.length)}
                </button>
              ) : (
                <span>
                  {feedback.count} pieces of feedback
                  {feedback.authors.length ? ` from ${names(feedback.authors, feedback.authors.length)}` : ''}
                </span>
              )}
            </span>
          )}
          {handed && handed.count > 0 && (
            <span className="catchup-item">
              <ArrowRightLeft size={13} />
              {handed.count === 1 && handed.items[0].review_id ? (
                <button type="button" className="linkish" onClick={() => onOpenReview(handed.items[0].review_id)}>
                  {handed.items[0].label} was handed to you
                </button>
              ) : (
                <button type="button" className="linkish" onClick={() => onOpenView('team')}>
                  {handed.count === 1 ? `${handed.items[0].label} was` : `${handed.count} jobs were`} handed to you
                </button>
              )}
            </span>
          )}
          {finished && finished.count > 0 && (
            <span className="catchup-item">
              <CheckCircle2 size={13} color="var(--green)" />
              <button type="button" className="linkish" onClick={() => onOpenView('team')}>
                {finished.count === 1
                  ? `${finished.items[0].label} finished${finished.items[0].by ? ` by ${finished.items[0].by}` : ''}`
                  : `${finished.count} jobs finished`}
              </button>
            </span>
          )}
          {tickets > 0 && (
            <span className="catchup-item">
              <Inbox size={13} />
              <button type="button" className="linkish" onClick={() => onOpenView('tickets')}>
                {tickets} new ticket{tickets === 1 ? '' : 's'}
              </button>
            </span>
          )}
          {failed > 0 && (
            <span className="catchup-item warn">
              <AlertTriangle size={13} />
              <button type="button" className="linkish" onClick={() => onOpenView('team')}>
                {failed} agent run{failed === 1 ? '' : 's'} failed
              </button>
            </span>
          )}
        </div>
      </div>
      <button type="button" className="btn ghost sm" onClick={dismiss} title="Hide until something new happens" aria-label="Dismiss">
        <X size={13} />
      </button>
    </div>
  )
}
