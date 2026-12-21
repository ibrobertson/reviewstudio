import { useState } from 'react'
import { createPortal } from 'react-dom'
import { req } from '../api'
import { errorMessage } from '../utils'
import { Modal } from './Modal'
import type { Target } from './planning'

type Props = {
  url: string
  parent?: Target
  items: Target[]
  saved: (milestone: string) => void
  close: () => void
}

const newKey = () => Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-')

export function NewRoadmapItem({ url, parent, items, saved, close }: Props) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [key, setKey] = useState(newKey)
  const [existing, setExisting] = useState('')
  const kind = parent ? 'feature' : 'milestone'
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
      title: reuse.get(existing) || text('title'),
      item_id: existing || undefined,
      outcome_md: text('goal'),
      criteria: text('checks')
        .split('\n')
        .map((v) => v.trim())
        .filter(Boolean),
      milestone_id: parent?.item_id,
      supporting: data.has('supporting'),
      position: Math.max(0, ...siblings.map((t) => t.position)) + 1,
      state: 'confirmed',
      expected_version: 0,
      idempotency_key: key,
    }
    try {
      const result = await req<{ results: { milestone_id: string }[] }>(url, {
        method: 'POST',
        body: JSON.stringify({ changes: [change] }),
      })
      saved(result.results[0].milestone_id)
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  return createPortal(
    <Modal open title={parent ? 'Add feature to ' + parent.item_id : 'Add milestone'} busy={busy} onClose={close}>
      <form
        className="plan-editor"
        onChange={() => setKey(newKey())}
        onSubmit={(e) => {
          e.preventDefault()
          submit(new FormData(e.currentTarget))
        }}
      >
        {parent && reuse.size > 0 && (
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
        {!existing && (
          <label>
            Title
            <input name="title" required maxLength={300} pattern=".*\S.*" />
          </label>
        )}
        <label>
          Outcome
          <textarea name="goal" required rows={3} />
        </label>
        <label>
          Acceptance criteria, one per line
          <textarea name="checks" required rows={3} />
        </label>
        {parent && (
          <label>
            <span>
              <input name="supporting" type="checkbox" /> Supporting work · excluded from milestone acceptance counts
            </span>
          </label>
        )}
        <span className="muted">This confirms the plan. Acceptance is a separate owner decision.</span>
        {error && <p role="alert">{error}</p>}
        <button className="btn primary" disabled={busy}>
          Add {kind}
        </button>
      </form>
    </Modal>,
    document.body,
  )
}
