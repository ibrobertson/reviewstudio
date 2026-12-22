import { useState } from 'react'
import { createPortal } from 'react-dom'
import { req } from '../api'
import { errorMessage } from '../utils'
import { Modal } from './Modal'
import type { Target } from './planning'

type Props = {
  url: string
  parent?: Target
  target?: Target
  items: Target[]
  saved: (milestone: string, supporting: boolean) => void
  close: () => void
}

const newKey = () => Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-')

export function RoadmapEditor({ url, parent, target, items, saved, close }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [key, setKey] = useState(newKey)
  const [existing, setExisting] = useState('')
  const [checks, setChecks] = useState(target?.criteria ?? [])
  const kind = target?.kind ?? (parent ? 'feature' : 'milestone')
  const isFeature = kind === 'feature'
  const heading = target
    ? 'Edit ' + kind + ' · ' + target.milestone_id + (isFeature ? ' · ' + target.item_id : '')
    : parent
      ? 'Add feature to ' + parent.item_id
      : 'Add milestone'
  const siblings = items.filter((t) => t.kind === kind && (!parent || t.milestone_id === parent.item_id))
  const reuse = new Map(
    items
      .filter(
        (t) => t.kind === 'feature' && t.state === 'confirmed' && !siblings.some((s) => s.item_id === t.item_id),
      )
      .map((t) => [t.item_id, t.title]),
  )
  async function submit(data: FormData) {
    if (busy) return
    setBusy(true)
    setError('')
    const text = (name: string) => String(data.get(name) || '').trim()
    const change = {
      kind,
      title: target?.title ?? (reuse.get(existing) || text('title')),
      item_id: target?.item_id || existing || undefined,
      outcome_md: text('goal'),
      criteria: target
        ? checks.map((v) => v.trim()).filter(Boolean)
        : text('checks')
            .split('\n')
            .map((v) => v.trim())
            .filter(Boolean),
      milestone_id: isFeature ? (target?.milestone_id ?? parent?.item_id) : undefined,
      supporting: data.has('supporting'),
      position: target?.position ?? Math.max(0, ...siblings.map((t) => t.position)) + 1,
      state: target?.state ?? 'confirmed',
      expected_version: target?.revision ?? 0,
      expected_decision_version: target?.decision_version,
      idempotency_key: key,
    }
    if (
      target &&
      change.outcome_md === target.outcome_md &&
      change.supporting === target.supporting &&
      JSON.stringify(change.criteria) === JSON.stringify(target.criteria)
    ) {
      setError('Change the outcome, criteria or scope before saving.')
      setBusy(false)
      return
    }
    try {
      const result = await req<{ results: { milestone_id: string }[] }>(url, {
        method: 'POST',
        body: JSON.stringify({ changes: [change] }),
      })
      saved(result.results[0].milestone_id, change.supporting)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  return createPortal(
    <Modal open title={heading} busy={busy} onClose={close}>
      <form
        className="plan-editor"
        onChange={() => setKey(newKey())}
        onSubmit={(e) => {
          e.preventDefault()
          submit(new FormData(e.currentTarget))
        }}
      >
        {!target && parent && reuse.size > 0 && (
          <label>
            Feature
            <select value={existing} onChange={(e) => setExisting(e.target.value)}>
              <option value="">New feature</option>
              {[...reuse].map(([id, title]) => (
                <option key={id} value={id}>
                  {id} · {title}
                </option>
              ))}
            </select>
          </label>
        )}
        {target && (
          <strong>
            {target.title} · Revision {target.revision}
          </strong>
        )}
        {!target && !existing && (
          <label>
            Title
            <input name="title" required maxLength={300} pattern=".*\S.*" />
          </label>
        )}
        <label>
          Outcome
          <textarea name="goal" required rows={3} defaultValue={target?.outcome_md} />
        </label>
        {target ? (
          <>
            {checks.map((check, i) => (
              <label key={i}>
                Criterion {i + 1}
                <textarea
                  rows={2}
                  value={check}
                  onChange={(e) => setChecks(checks.map((v, j) => (i === j ? e.target.value : v)))}
                />
              </label>
            ))}
            <span className="muted">Clear a criterion to remove it. Keep at least one.</span>
            <button className="btn sm" type="button" onClick={() => setChecks([...checks, ''])}>
              Add criterion
            </button>
          </>
        ) : (
          <label>
            Acceptance criteria, one per line
            <textarea name="checks" required rows={3} />
          </label>
        )}
        {isFeature && (
          <label>
            <span>
              <input name="supporting" type="checkbox" defaultChecked={target?.supporting} /> Supporting work ·
              excluded from milestone acceptance counts
            </span>
          </label>
        )}
        <span className="muted">
          {target
            ? target.state === 'proposed'
              ? 'Saving keeps this proposal pending.'
              : 'This creates a new revision for ' +
                target.milestone_id +
                '. Existing decisions stay in history. The new revision needs its own owner decision.'
            : 'This confirms the plan. Acceptance is a separate owner decision.'}
        </span>
        {error && <p role="alert">{error}</p>}
        <button className="btn primary" disabled={busy || (!!target && !checks.some((c) => c.trim()))}>
          {target ? 'Save revision' : 'Add ' + kind}
        </button>
      </form>
    </Modal>,
    document.body,
  )
}
