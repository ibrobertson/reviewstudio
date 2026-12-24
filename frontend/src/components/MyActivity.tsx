import { useEffect, useState } from 'react'
import { ChevronRight, FilePenLine, MessageSquare, MessagesSquare, PencilRuler, Reply, Ticket } from 'lucide-react'
import { req, studioDate } from '../api'
import { errorMessage } from '../utils'

const kinds = {
  feedback: ['Feedback', FilePenLine],
  redline: ['Redlines', PencilRuler],
  ticket: ['Tickets & ideas', Ticket],
  reply: ['Replies', Reply],
  post: ['Hub posts', MessagesSquare],
  comment: ['Hub comments', MessageSquare],
} as const
export type ActivityEntry = {
  kind: keyof typeof kinds
  title: string
  excerpt: string
  created_at: string
  project?: string
  ticket_id?: string
  feedback_id?: string
  review_id?: string
  post_id?: string
  comment_id?: number
}
type Result = {items: ActivityEntry[]; next: string}

export function MyActivity({ open }: { open: (entry: ActivityEntry) => void }) {
  const [kind, setKind] = useState('')
  const [pages, setPages] = useState<string[]>([])
  const [data, setData] = useState<Result>()
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    setData(undefined)
    setError('')
    const query = new URLSearchParams({ kind, before: pages.at(-1) || '' })
    req<Result>('/api/me/activity?' + query, {signal: controller.signal})
      .then(result => { if (!controller.signal.aborted) setData(result) })
      .catch(e => { if (!controller.signal.aborted) setError(errorMessage(e)) })
    return () => controller.abort()
  }, [kind, pages])
  const page = (stack: string[]) => {
    setPages(stack)
    window.scrollTo(0, 0)
  }
  return <section className="personal-page">
    <div className="page-title">
      <div>
        <div className="eyebrow">Across your games</div>
        <h1>My activity</h1>
        <p className="subtitle">Your contributions to reviews, tickets and the Community Hub.</p>
      </div>
      <select aria-label="Activity type" value={kind} onChange={e => { setKind(e.target.value); page([]) }}>
        <option value="">All activity</option>
        {Object.entries(kinds).map(([key, [name]]) => <option key={key} value={key}>{name}</option>)}
      </select>
    </div>
    {error ? <p role="alert">{error} <button className="btn sm" onClick={() => page([...pages])}>Retry</button></p>
      : !data ? <p>Loading activity…</p>
      : !data.items.length ? <p className="panel personal-empty">No contributions to show here yet.</p>
      : <div className="panel activity-list">
        {data.items.map((entry, i) => {
          const [name, Icon] = kinds[entry.kind]
          return <button key={i} onClick={() => open(entry)}>
            <Icon size={18} />
            <span className="activity-main">
              <span className="activity-meta">{name}{entry.project && ' · ' + entry.project}
                <time dateTime={entry.created_at}>{studioDate(entry.created_at).toLocaleString()}</time>
              </span>
              <strong>{entry.title}</strong>
              {entry.excerpt && <span className="activity-excerpt">{entry.excerpt}</span>}
            </span>
            <ChevronRight size={15}/>
          </button>
        })}
      </div>}
    <div className="notes-controls">
      {!!pages.length && <button className="btn sm" onClick={() => page(pages.slice(0,-1))}>Newer activity</button>}
      {data?.next && <button className="btn sm" onClick={() => page([...pages, data.next])}>Older activity</button>}
    </div>
  </section>
}
