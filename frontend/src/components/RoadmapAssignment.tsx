import { useState } from 'react'
import { createPortal } from 'react-dom'
import { req } from '../api'
import { errorMessage } from '../utils'
import { Modal } from './Modal'
import type { Index, Target, Order } from './planning'

export type Assignment = { order: Order; source?: Target; index: Index }

type Props = Assignment & {
  url: string
  saved: (message: string) => void
  close: () => void
}

// Keep the versions from the moment the dialog opened, even if the workspace polls.
export function RoadmapAssignment({ order, source, index, url, saved, close }: Props) {
  const [mode, setMode] = useState<'move' | 'share' | 'remove'>(source ? 'move' : 'share')
  const [milestone, setMilestone] = useState('')
  const [feature, setFeature] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [key, setKey] = useState(() => crypto.getRandomValues(new Uint32Array(4)).join('-'))
  const wo = order.wo
  const links = index.plan.links.filter((l) => l.wo === wo)
  const linkFor = (f: Target) => links.find((l) => l.feature_id === f.item_id && l.milestone_id === f.milestone_id)
  const confirmed = index.features.filter((f) => f.state === 'confirmed')
  const linked = confirmed.filter((f) => linkFor(f)?.state === 'confirmed')
  const available = confirmed.filter((f) => !linked.includes(f))
  const milestones = index.items.filter(
    (t) => t.kind === 'milestone' && t.state === 'confirmed' && available.some((f) => f.milestone_id === t.item_id),
  )
  const choices = available.filter((f) => f.milestone_id === milestone)
  const destination = choices.find((f) => f.item_id === feature)
  const verb = mode === 'remove' ? 'Remove link' : mode === 'move' ? 'Move' : source ? 'Also link' : 'Assign'
  const name = (t: Target) => [t.milestone_id, t.item_id, t.title].join(' · ')
  async function submit() {
    if (busy || (!destination && mode !== 'remove')) return
    const change = (f: Target, state: string) => ({
      wo,
      milestone_id: f.milestone_id,
      feature_id: f.item_id,
      state,
      expected_revision: f.revision,
      expected_version: linkFor(f)?.version ?? 0,
      idempotency_key: key + '-' + state,
    })
    const changes = []
    if (source && mode !== 'share') changes.push(change(source, 'removed'))
    if (destination && mode !== 'remove') changes.push(change(destination, 'confirmed'))
    setBusy(true)
    setError('')
    try {
      await req(url, { method: 'POST', body: JSON.stringify({ changes }) })
      saved(
        mode === 'remove'
          ? wo + ' removed from ' + name(source!)
          : wo + (mode === 'move' ? ' moved to ' : ' linked to ') + name(destination!),
      )
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  return createPortal(
    <Modal open title={(source ? 'Manage links for ' : 'Assign ') + wo} onClose={close} busy={busy}>
      <form
        className="plan-editor"
        onChange={() => {
          setError('')
          setKey(crypto.getRandomValues(new Uint32Array(4)).join('-'))
        }}
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <strong>{order.title}</strong>
        {source && (
          <>
            <span>Selected link · {name(source)}</span>
            {linked.length > 1 && (
              <span className="muted">
                Also linked to{' '}
                {linked
                  .filter((f) => f !== source)
                  .map(name)
                  .join(', ')}
              </span>
            )}
            <label>
              Action
              <select value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
                <option value="move">Move · replace the selected link</option>
                <option value="share">Also link · keep all current links</option>
                <option value="remove">Remove the selected link</option>
              </select>
            </label>
          </>
        )}
        {mode === 'remove' ? (
          <p>
            {linked.length === 1 ? 'This order will appear in Unassigned.' : 'All other feature links will remain.'}
          </p>
        ) : milestones.length ? (
          <>
            <label>
              Destination milestone
              <select
                required
                value={milestone}
                onChange={(e) => {
                  setMilestone(e.target.value)
                  setFeature('')
                }}
              >
                <option value="">Choose a milestone</option>
                {milestones.map((m) => (
                  <option key={m.item_id} value={m.item_id}>
                    {m.item_id} · {m.title}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Destination feature
              <select required disabled={!milestone} value={feature} onChange={(e) => setFeature(e.target.value)}>
                <option value="">Choose a feature</option>
                {choices.map((f) => (
                  <option key={f.item_id} value={f.item_id}>
                    {f.item_id} · {f.title}
                    {f.supporting ? ' (supporting)' : ''}
                  </option>
                ))}
              </select>
            </label>
            {destination && linkFor(destination)?.state === 'proposed' && (
              <span>This confirms the proposed link.</span>
            )}
          </>
        ) : (
          <p>No other confirmed features are available. Add a feature on Roadmap first.</p>
        )}
        <span className="muted">
          The work order, checkout, reviews and dependencies stay together. Only the feature links change.
        </span>
        {error && <p role="alert">{error}</p>}
        <button
          className={'btn ' + (mode === 'remove' ? 'danger' : 'primary')}
          disabled={busy || (mode !== 'remove' && !destination)}
        >
          {verb}
        </button>
      </form>
    </Modal>,
    document.body,
  )
}
