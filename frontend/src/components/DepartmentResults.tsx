import { useEffect, useState } from 'react'
import { ChevronRight, ClipboardCheck, Download } from 'lucide-react'
import { req } from '../api'
import { errorMessage } from '../utils'
import { stamp } from './planning'

type Result = {
  result_id: number
  claim_id: number
  created_at: string
  producer: string
  agent: string
  role: string
  summary: string
  status: 'partial' | 'blocked' | 'done'
  gaps: string[]
  checks_and_results: { name: string; outcome: string; evidence_ids: string[] }[]
  evidence: { id: string; description: string; filename: string; size?: number }[]
  remaining_risks: string[]
  changed_paths: string[]
  branch: string
  revision: string
  assignment_revision: string
  next_step: string
  review_draft: { title: string; note: string; round_label: string }
}
type Page = { results: Result[]; next_before_id: number | null }

function History({ url }: { url: string }) {
  const [rows, setRows] = useState<Result[]>([])
  const [before, setBefore] = useState<number>()
  const [next, setNext] = useState<number | null>(null)
  const [retry, setRetry] = useState(0)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  useEffect(() => {
    const abort = new AbortController()
    setLoading(true)
    setError('')
    req<Page>(url + (before ? '?before_id=' + before : ''), { signal: abort.signal })
      .then(page => {
        if (abort.signal.aborted) return
        setRows(old => before ? [...old, ...page.results] : page.results)
        setNext(page.next_before_id)
      })
      .catch(e => { if (!abort.signal.aborted) setError(errorMessage(e)) })
      .finally(() => { if (!abort.signal.aborted) setLoading(false) })
    return () => abort.abort()
  }, [url, before, retry])

  return (
    <div className="replies result-history">
      {rows.map(r => (
        <div key={r.result_id}>
          <div className="line">
            <strong>{r.role}</strong>
            <span>{r.producer} · {r.agent}</span>
            <time>{stamp(r.created_at)}</time>
            <span className="result-status">{r.status === 'done' ? 'Work reported done' : r.status}</span>
          </div>
          <p>{r.summary}</p>
          {r.gaps.length > 0 && <div className="result-gaps">
            <strong>Needs follow-up</strong>
            <ul>{r.gaps.map((gap, i) => <li key={i}>{gap}</li>)}</ul>
          </div>}
          <p><b>Next step</b> · {r.next_step}</p>
          {r.remaining_risks.map((risk, i) => <p key={i}><b>Risk</b> · {risk}</p>)}
          <details>
            <summary><ChevronRight /> Checks and evidence</summary>
            {r.checks_and_results.map((check, i) => (
              <p key={i}><strong>{check.outcome.replace('_', ' ')}</strong> · {check.name}
                {check.evidence_ids.length > 0 && <small> [{check.evidence_ids.join(', ')}]</small>}
              </p>
            ))}
            {r.evidence.map(e => (
              <p key={e.id}>
                <b>[{e.id}]</b> {e.description}{' '}
                {e.size && <a href={url + '/' + r.result_id + '/' + e.id} download>
                  <Download size={13} /> {e.filename}
                </a>}
              </p>
            ))}
            <p>Checkout #{r.claim_id} · Assignment {r.assignment_revision.slice(0, 10)}</p>
            {r.branch && <p>Branch · <code>{r.branch}</code></p>}
            {r.revision && <p>Commit · <code>{r.revision}</code></p>}
            {r.changed_paths.map(path => <div key={path}><code>{path}</code></div>)}
          </details>
          <details>
            <summary><ChevronRight /> Review draft · {r.review_draft.round_label}</summary>
            <strong>{r.review_draft.title}</strong>
            <p>{r.review_draft.note}</p>
          </details>
        </div>
      ))}
      {loading && <span>Loading results…</span>}
      {error && <p role="alert">{error} <button className="btn sm" onClick={() => setRetry(n => n+1)}>Retry</button></p>}
      {!loading && !error && next && <button className="btn sm" onClick={() => setBefore(next)}>Older results</button>}
    </div>
  )
}

export function DepartmentResults({ url, count }: { url: string; count: number }) {
  const [open, setOpen] = useState(false)
  return (
    <details className="extra" onToggle={event => setOpen(event.currentTarget.open)}>
      <summary><ChevronRight /><ClipboardCheck />Department results <span className="count">{count}</span></summary>
      {open && <History key={url + ':' + count} url={url} />}
    </details>
  )
}
