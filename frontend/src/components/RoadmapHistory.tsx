import { useEffect, useState } from 'react'
import { createPortal } from 'react-dom'
import { req } from '../api'
import { errorMessage } from '../utils'
import { Modal } from './Modal'
import { MarkdownView } from './MarkdownView'
import { stamp, type Target } from './planning'

type Edition = Pick<Target, 'revision' | 'state' | 'outcome_md' | 'criteria' | 'supporting'> & {
  created_at: string
  author: string | null
  via_agent: boolean
  decisions: (Pick<Target, 'check_evidence'> & {
    decision: NonNullable<Target['decision']>
    version: number
    evidence_md: string
    decided_at: string
    author: string | null
  })[]
}

export const decisionLabels = { accepted: 'Accepted', changes_requested: 'Changes requested', reopened: 'Reopened' }

export function RoadmapHistory({ url, target, close }: { url: string; target: Target; close: () => void }) {
  const [editions, setEditions] = useState<Edition[]>()
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    const query = new URLSearchParams({ milestone_id: target.milestone_id, item_id: target.item_id })
    req<{ revisions: Edition[] }>(url + '/history?' + query, { signal: controller.signal })
      .then((data) => setEditions(data.revisions))
      .catch((e) => {
        if (!controller.signal.aborted) setError(errorMessage(e))
      })
    return () => controller.abort()
  }, [url, target])
  return createPortal(
    <Modal
      open
      title={'Revision history · ' + target.milestone_id + (target.kind === 'feature' ? ' · ' + target.item_id : '')}
      onClose={close}
      maxWidth={680}
    >
      <div className="plan-history">
        <strong>{target.title}</strong>
        {error ? <p role="alert">{error}</p> : !editions && <p>Loading history…</p>}
        {editions?.map((r, i) => (
          <details key={r.revision} open={!i}>
            <summary>
              Revision {r.revision} · {r.state}
              {r.supporting ? ' · supporting' : ''} · {stamp(r.created_at)}
            </summary>
            <span className="muted">
              {r.author || 'Former contributor'}
              {r.via_agent ? ' via producer' : ''}
            </span>
            <MarkdownView text={r.outcome_md} />
            <ol>
              {r.criteria.map((check, j) => (
                <li key={j}>
                  <MarkdownView text={check} />
                </li>
              ))}
            </ol>
            {r.decisions.length === 0 && <p className="muted">No owner decision recorded.</p>}
            {r.decisions.map((d) => (
              <section key={d.version}>
                <b>
                  {decisionLabels[d.decision]} · {d.author || 'Owner'} · {stamp(d.decided_at)}
                </b>
                <MarkdownView text={d.evidence_md} />
                {Object.entries(d.check_evidence).map(([n, v]) => (
                  <div key={n}>
                    <b>Evidence for criterion {n}</b>
                    <MarkdownView text={v} />
                  </div>
                ))}
              </section>
            ))}
          </details>
        ))}
      </div>
    </Modal>,
    document.body,
  )
}
