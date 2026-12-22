import { OrderLink } from './OrderLink'
import { useState } from 'react'
import { ChevronRight, Network } from 'lucide-react'
import { req } from '../api'
import { errorMessage } from '../utils'
import { targetKey, type Dependency, type Link, type Index } from './planning'

// Mount the large project pickers only when requested, even with all cards expanded.
export function OrderLinks({ index, wo, reload }: { index: Index; wo: string; reload: () => void }) {
  const [show, setShow] = useState(false)
  return (
    <details className="extra" onToggle={(e) => setShow(e.currentTarget.open)}>
      <summary>
        <ChevronRight />
        <Network />
        Roadmap links and blockers
      </summary>
      {show && <LinkEditor index={index} wo={wo} reload={reload} />}
    </details>
  )
}

function LinkEditor({ index, wo, reload }: { index: Index; wo: string; reload: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [feature, setFeature] = useState('')
  const [prerequisite, setPrerequisite] = useState('')
  const [reason, setReason] = useState('')
  const { plan, features, byId } = index
  const links = plan.links.filter((l) => l.wo === wo)
  const edges = plan.dependencies.filter((d) => d.waiting_wo === wo)
  const active = edges.filter((d) => d.state === 'confirmed' || d.state === 'proposed')
  const targets = features.filter(
    (f) =>
      f.state === 'confirmed' &&
      !links.some((l) => l.state !== 'removed' && l.feature_id === f.item_id && l.milestone_id === f.milestone_id),
  )
  const selected = targets.find((t) => targetKey(t) === feature)
  const candidates = index.orders.filter(
    (o) =>
      o.wo !== wo && o.stage !== 'done' && o.stage !== 'untracked' && !active.some((d) => d.prerequisite_wo === o.wo),
  )
  async function edit(record: Link | Dependency, state: string) {
    if (busy) return
    const { version, ...fields } = record
    const change = {
      ...fields,
      state,
      expected_version: version,
      idempotency_key: Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-'),
    }
    setError('')
    setBusy(true)
    try {
      await req('/api/projects/' + encodeURIComponent(plan.project) + '/roadmap', {
        method: 'POST',
        body: JSON.stringify({ changes: [change] }),
      })
      setFeature('')
      setPrerequisite('')
      setReason('')
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
      reload()
    }
  }
  return (
    <div className="technical">
      <b>Feature assignments</b>
      {links
        .filter((l) => l.state !== 'removed')
        .map((l) => (
          <div className="line" key={l.milestone_id + l.feature_id}>
            {l.milestone_id} · {l.feature_id} · {l.state}
            <button
              disabled={busy}
              className="button"
              onClick={() => {
                if (confirm('Remove this feature link for ' + wo + '?')) edit(l, 'removed')
              }}
            >
              Remove link
            </button>
          </div>
        ))}
      {!!targets.length && (
        <div className="line">
          <select aria-label="Feature target" value={feature} onChange={(e) => setFeature(e.target.value)}>
            <option value="">Choose a milestone and feature</option>
            {targets.map((f) => (
              <option key={targetKey(f)} value={targetKey(f)}>
                {f.milestone_id} · {f.item_id} · {f.title}
              </option>
            ))}
          </select>
          <button
            className="button"
            disabled={busy || !selected}
            onClick={() => {
              if (!selected) return
              const { item_id: feature_id, milestone_id } = selected
              const version =
                links.find((l) => l.feature_id === feature_id && l.milestone_id === milestone_id)?.version || 0
              edit({ wo, feature_id, milestone_id, version, state: 'confirmed' }, 'confirmed')
            }}
          >
            Link feature
          </button>
        </div>
      )}
      {!targets.length && <span>Confirm a feature in Roadmap before adding a new link.</span>}
      <b>Prerequisites for {wo}</b>
      {active.map((d) => (
        <div key={d.prerequisite_wo} className="line">
          <OrderLink wo={d.prerequisite_wo} /> · {byId.get(d.prerequisite_wo)?.title} · {d.reason_md}
          {d.state === 'proposed' && (
            <button className="button" disabled={busy} onClick={() => edit(d, 'confirmed')}>
              Confirm blocker
            </button>
          )}
          <button
            className="button"
            disabled={busy}
            onClick={() => {
              if (confirm('Clear ' + d.prerequisite_wo + ' as a blocker for ' + wo + '?'))
                edit(d, d.state === 'proposed' ? 'removed' : 'resolved')
            }}
          >
            {d.state === 'proposed' ? 'Dismiss proposal' : 'Resolve blocker'}
          </button>
        </div>
      ))}
      <div className="line">
        <select
          aria-label="Prerequisite work order"
          value={prerequisite}
          onChange={(e) => setPrerequisite(e.target.value)}
        >
          <option value="">Choose the order blocking {wo}</option>
          {candidates.map((o) => (
            <option key={o.wo} value={o.wo}>
              {o.wo} · {o.title}
            </option>
          ))}
        </select>
        <input
          placeholder="Why is this needed?"
          aria-label="Dependency reason"
          value={reason}
          onChange={(e) => setReason(e.target.value)}
        />
        <button
          className="button"
          disabled={busy || !reason.trim() || !candidates.some((o) => o.wo === prerequisite)}
          onClick={() =>
            edit(
              {
                waiting_wo: wo,
                prerequisite_wo: prerequisite,
                reason_md: reason.trim(),
                state: 'confirmed',
                version: edges.find((d) => d.prerequisite_wo === prerequisite)?.version || 0,
              },
              'confirmed',
            )
          }
        >
          Add blocker
        </button>
      </div>
      <span>Changes here leave work order stages and checkouts in place.</span>
      {error && <p role="alert">{error}</p>}
    </div>
  )
}
