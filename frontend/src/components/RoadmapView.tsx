import { NewRoadmapItem } from './NewRoadmapItem'
import { useEffect, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  ChevronRight,
  Flag,
  GitFork,
  Layers,
  Network,
  Target as TargetIcon,
} from 'lucide-react'
import { createPortal } from 'react-dom'
import { req } from '../api'
import { errorMessage } from '../utils'
import { MarkdownView } from './MarkdownView'
import { Modal } from './Modal'
import { Ownership, Status, targetKey, toggle, type Focus, type Index, type Link, type Target } from './planning'

type Props = {
  index: Index
  url: string
  isDirector: boolean
  reload: () => void
  visit: (f: Focus) => void
  destination?: Target
  back?: () => void
  showBoard: () => void
}

const decisionLabels = { accepted: 'Accepted', changes_requested: 'Changes requested', reopened: 'Reopened' }
const intentKey = () => Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-')

function Decision({ target, url, reload }: { target: Target; url: string; reload: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [intent, setIntent] = useState<{ decision: keyof typeof decisionLabels; key: string }>()
  const [evidence, setEvidence] = useState('')
  const accepted = target.decision === 'accepted'
  async function submit() {
    if (busy || !intent || !evidence.trim()) return
    setBusy(true)
    try {
      await req(url + '/decisions', {
        method: 'POST',
        body: JSON.stringify({
          target: 'item',
          target_id: target.item_id,
          milestone_id: target.milestone_id,
          revision: target.revision,
          decision: intent.decision,
          expected_version: target.decision_version,
          evidence_md: evidence.trim(),
          idempotency_key: intent.key,
        }),
      })
      setIntent(undefined)
      setEvidence('')
      reload()
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
    }
  }
  const start = (decision: keyof typeof decisionLabels) => {
    setError('')
    setIntent({ decision, key: intentKey() })
  }
  const action =
    intent?.decision === 'accepted' ? 'Accept' : intent?.decision === 'reopened' ? 'Reopen' : 'Request changes'
  return (
    <div className="decision">
      {accepted ? (
        <button className="button" onClick={() => start('reopened')}>
          Reopen {target.kind}
        </button>
      ) : (
        <>
          <button className="button" onClick={() => start('accepted')}>
            Accept {target.kind}
          </button>
          <button className="button" onClick={() => start('changes_requested')}>
            Request changes
          </button>
        </>
      )}
      {intent &&
        createPortal(
          <Modal
            open
            busy={busy}
            title={action + ' · ' + target.milestone_id + (target.kind === 'feature' ? ' · ' + target.item_id : '')}
            onClose={() => setIntent(undefined)}
          >
            <form
              onSubmit={(e) => {
                e.preventDefault()
                submit()
              }}
            >
              <b>
                {target.title} · Revision {target.revision}
              </b>
              <ul>
                {target.criteria.map((c, i) => (
                  <li key={i}>{c}</li>
                ))}
              </ul>
              <label>
                Decision evidence
                <textarea
                  style={{ width: '100%' }}
                  required
                  rows={4}
                  value={evidence}
                  onChange={(e) => {
                    setEvidence(e.target.value)
                    setIntent({ ...intent, key: intentKey() })
                  }}
                />
              </label>
              {error && <p role="alert">{error}</p>}
              <button className="btn primary" disabled={busy || !evidence.trim()}>
                {action}
              </button>
            </form>
          </Modal>,
          document.body,
        )}
    </div>
  )
}

function blockers(index: Index, links: Link[]) {
  const waiting = new Map<string, Set<string>>()
  for (const { wo } of links) {
    for (const child of index.children.get(wo) || []) {
      if (!waiting.has(child)) waiting.set(child, new Set())
      waiting.get(child)!.add(wo)
    }
  }
  return waiting
}

export function RoadmapView({ index, url, isDirector, reload, visit, destination, back, showBoard }: Props) {
  const { plan, items, features, byId, dept, links } = index
  const milestones = items.filter((t) => t.kind === 'milestone')
  const [adding, setAdding] = useState<{ parent?: Target }>()
  const [supportOpen, setSupportOpen] = useState(new Set<string>())
  const { all: totals, assigned, unassigned } = plan.coverage
  const canEdit = plan.production.can_author_orders
  const current = plan.priority?.current_milestone
  const currentPosition = milestones.findIndex((m) => m.item_id === current)
  const [opened, setOpen] = useState(new Set<string>())
  const [expanded, setExpanded] = useState(new Set([current || milestones[0]?.item_id]))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!destination) return
    if (destination.supporting) setSupportOpen((v) => new Set([...v, destination.milestone_id]))
    setExpanded((v) => new Set([...v, destination.milestone_id]))
    setOpen((v) => new Set([...v, targetKey(destination)]))
    const frame = requestAnimationFrame(() =>
      document.getElementById(targetKey(destination))?.scrollIntoView({ block: 'start' }),
    )
    return () => cancelAnimationFrame(frame)
  }, [destination])

  async function confirmPlan(t: Target, link?: Link) {
    if (busy) return
    const label = link ? link.wo + ' for ' + t.item_id : t.item_id + ' · ' + t.title
    if (!confirm('Confirm ' + label + ' in ' + t.milestone_id + '? Acceptance is a separate owner decision.')) return
    const change = link
      ? { feature_id: t.item_id, milestone_id: t.milestone_id, wo: link.wo, expected_version: link.version }
      : {
          item_id: t.item_id,
          kind: t.kind,
          title: t.title,
          outcome_md: t.outcome_md,
          criteria: t.criteria,
          position: t.position,
          supporting: t.supporting,
          milestone_id: t.kind === 'feature' ? t.milestone_id : undefined,
          expected_version: t.revision,
        }
    setBusy(true)
    setError('')
    try {
      await req(url, {
        method: 'POST',
        body: JSON.stringify({ changes: [{ ...change, state: 'confirmed', idempotency_key: intentKey() }] }),
      })
    } catch (e) {
      setError(errorMessage(e))
    } finally {
      setBusy(false)
      reload()
    }
  }

  function checks(t: Target) {
    const canConfirm =
      t.kind === 'milestone' || milestones.some((m) => m.item_id === t.milestone_id && m.state === 'confirmed')
    return (
      <>
        <MarkdownView text={t.outcome_md} />
        <div className="proof">
          <div>
            <b>{t.kind === 'feature' ? 'Acceptance criteria' : 'Exit criteria'}</b>
            {t.criteria.map((c, i) => (
              <div key={i}>
                <MarkdownView text={c} />
                {t.check_evidence[i + 1] && <MarkdownView text={t.check_evidence[i + 1]} />}
              </div>
            ))}
          </div>
          <div>
            <b>Owner decision</b>
            <p>
              {t.decision
                ? decisionLabels[t.decision]
                : t.state === 'proposed'
                  ? 'Proposal pending confirmation'
                  : 'Acceptance not recorded'}{' '}
              · Revision {t.revision}
            </p>
            {t.evidence_md && <MarkdownView text={t.evidence_md} />}
            {t.state === 'confirmed' && isDirector && (
              <Decision key={t.revision + '-' + t.decision_version} target={t} url={url} reload={reload} />
            )}
            {t.state === 'proposed' && canConfirm && plan.production.can_author_orders && (
              <button className="button" disabled={busy} onClick={() => confirmPlan(t)}>
                Confirm {t.kind}
              </button>
            )}
          </div>
        </div>
      </>
    )
  }

  function orderRow(wo: string, f?: Target, proposal?: Link) {
    const o = byId.get(wo)
    if (!o) return <p key={wo}>{wo} · Unavailable</p>
    return (
      <div key={wo}>
        <button
          className="wo-link"
          onClick={() => visit(f ? { feature: f, wo } : { wo })}
          aria-label={'Open ' + wo + ' in Production'}
        >
          <span className="wo-key">{o.wo}</span>
          <strong>{o.title}</strong>
          <span className="wo-meta">
            <Ownership o={o} />
            <span className="department">
              <Layers size={14} />
              {dept(o)}
            </span>
          </span>
          <span className="wo-stage">
            <Status o={o} />
            <ChevronRight size={16} />
          </span>
        </button>

        {proposal?.state === 'proposed' && f?.state === 'confirmed' && canEdit && (
          <button className="button" disabled={busy} onClick={() => confirmPlan(f, proposal)}>
            Confirm {o.wo} link
          </button>
        )}
      </div>
    )
  }

  function feature(f: Target) {
    const key = targetKey(f),
      open = opened.has(key)
    const direct = links(f)
    const confirmed = direct.filter((l) => l.state === 'confirmed' && f.state === 'confirmed')
    const pending = direct.filter((l) => !confirmed.includes(l))
    const { done, total } = f.work_orders
    const blocked = confirmed.filter((l) => index.children.has(l.wo) || byId.get(l.wo)?.stage === 'blocked').length
    return (
      <section key={key} className="feature" id={key}>
        <button className="f-title" aria-expanded={open} onClick={() => setOpen((v) => toggle(v, key))}>
          <span className="f-code">
            <ChevronRight size={16} />
            {f.item_id}
          </span>
          <strong>{f.title}</strong>
          <span className="f-progress">
            {confirmed.length
              ? done + ' of ' + total + ' WOs done'
              : pending.length
                ? pending.length + ' proposed ' + (pending.length === 1 ? 'link' : 'links')
                : 'No links'}
          </span>
          <span
            className={
              'badge ' +
              (f.decision === 'accepted' ? 'mint' : blocked ? 'red' : f.state === 'proposed' ? 'gold' : 'gray')
            }
          >
            {f.decision
              ? decisionLabels[f.decision]
              : f.state === 'proposed'
                ? 'Proposed'
                : blocked
                  ? blocked + ' blocked'
                  : !total
                    ? 'Planned'
                    : done === total
                      ? 'Needs proof'
                      : 'In progress'}
          </span>
        </button>
        {open && (
          <div className="f-body">
            {checks(f)}
            {[...blockers(index, direct)].map(([wo, parents]) => {
              const o = byId.get(wo)!
              return (
                <div className="dependency" key={wo}>
                  <div>
                    <span>
                      <GitFork size={15} />
                      <b>{wo}</b> blocks {[...parents].join(' and ')}
                    </span>
                    <p>{o.title}</p>
                    <Ownership o={o} />
                  </div>
                  <button className="button" onClick={() => visit({ feature: f, wo, tree: true })}>
                    View dependencies <Network size={15} />
                  </button>
                </div>
              )
            })}
            {direct.length > 0 && (
              <div className="f-links">
                <b>Work orders</b>
                <button onClick={() => visit({ feature: f })}>
                  Open in Production <ArrowRight size={15} />
                </button>
              </div>
            )}
            {confirmed.filter((l) => byId.get(l.wo)?.stage !== 'done').map((l) => orderRow(l.wo, f))}
            {done > 0 && (
              <details className="completed">
                <summary>
                  <ChevronRight />
                  Completed work orders ({done})
                </summary>
                {confirmed.filter((l) => byId.get(l.wo)?.stage === 'done').map((l) => orderRow(l.wo, f))}
              </details>
            )}
            {!!pending.length && <p className="hint">Proposed links · Excluded from progress</p>}
            {pending.map((l) => orderRow(l.wo, f, l))}
          </div>
        )}
      </section>
    )
  }

  return (
    <div className="planning roadmap">
      <div className="top">
        <h1>Roadmap</h1>
        {back && (
          <button className="button" onClick={back}>
            <ArrowLeft size={15} />
            Back to Production
          </button>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {plan.priority?.priority_md && (
        <div className="priority">
          <TargetIcon size={18} />
          <strong>Current priority</strong>
          <MarkdownView text={plan.priority.priority_md} />
        </div>
      )}
      <section className="coverage">
        <div>
          <strong>{totals.total} work orders</strong>
          <span>
            {totals.done} done · {totals.open} open
          </span>
          <span>{assigned.total} linked to features</span>
        </div>
        <details>
          <summary>
            <ChevronRight />
            Unassigned ({unassigned.length})
          </summary>
          <p className="hint">
            {unassigned.length
              ? 'No confirmed feature link. Open an order in Production to review its links.'
              : 'All work orders have confirmed links.'}
          </p>
          {unassigned.map((wo) => orderRow(wo))}
        </details>
      </section>
      {adding && (
        <NewRoadmapItem
          url={url}
          items={plan.items}
          parent={adding.parent}
          close={() => setAdding(undefined)}
          saved={(id) => {
            setExpanded((v) => new Set([...v, id]))
            setAdding(undefined)
            reload()
          }}
        />
      )}
      <div className="road-label">
        <h2>Milestones</h2>
        <span>Shared work orders count once per milestone and once overall.</span>
        {canEdit && (
          <button className="button" onClick={() => setAdding({})}>
            Add milestone
          </button>
        )}
      </div>
      {!milestones.length && (
        <div className="session-panel">
          No milestones recorded yet.
          <button className="button" onClick={showBoard}>
            Open published board and backlogs
          </button>
        </div>
      )}
      {milestones.map((m, position) => {
        const id = m.item_id,
          open = expanded.has(id),
          active = id === current
        const targets = features.filter((f) => f.milestone_id === id)
        const scope = targets.filter((f) => f.state === 'confirmed' && m.state === 'confirmed')
        const required = scope.filter((f) => !f.supporting)
        const support = scope.filter((f) => f.supporting)
        const supportingOrders = new Set(
          support
            .flatMap(links)
            .filter((l) => l.state === 'confirmed')
            .map((l) => l.wo),
        )
        const showingSupport = supportOpen.has(id)
        const proposals = targets.filter((f) => !scope.includes(f))
        const official = scope.flatMap(links).filter((l) => l.state === 'confirmed')
        const all = (!support.length || showingSupport) && targets.every((f) => opened.has(targetKey(f)))
        return (
          <section key={id} className={'milestone' + (active ? ' current' : '')}>
            <button className="m-title" aria-expanded={open} onClick={() => setExpanded((v) => toggle(v, id))}>
              <ChevronRight size={17} />
              <span className="m-code">{id}</span>
              <strong>{m.title}</strong>
              {m.work_orders.total > 0 && (
                <span className="f-progress">
                  {m.work_orders.done} of {m.work_orders.total} WOs done
                </span>
              )}
              <span className={'badge ' + (active ? 'orange' : m.decision === 'accepted' ? 'mint' : 'gray')}>
                {active && m.decision ? 'Current · ' : ''}
                {m.decision
                  ? decisionLabels[m.decision]
                  : active
                    ? 'Current'
                    : m.state === 'proposed'
                      ? 'Proposed'
                      : position < currentPosition
                        ? 'Earlier'
                        : currentPosition >= 0 && position === currentPosition + 1
                          ? 'Next'
                          : 'Planned'}
              </span>
            </button>
            {open && (
              <div className="m-body">
                <div className="exit">
                  <Flag size={15} />
                  <div>{checks(m)}</div>
                </div>
                {(targets.length > 0 || canEdit) && (
                  <div className="feature-controls">
                    <span>
                      {scope.length > 0 && (
                        <>
                          <b>
                            {required.filter((f) => f.decision === 'accepted').length} of {required.length} required
                            features accepted
                          </b>
                          {' · '}
                          {blockers(index, official).size} blockers
                        </>
                      )}
                      {!!proposals.length && (
                        <b>
                          {scope.length ? ' · ' : ''}
                          {proposals.length} proposed features
                        </b>
                      )}
                    </span>
                    {canEdit && m.state === 'confirmed' && (
                      <button onClick={() => setAdding({ parent: m })}>Add feature</button>
                    )}
                    {targets.length > 0 && (
                      <button
                        onClick={() => {
                          setSupportOpen((prev) => {
                            const next = new Set(prev)
                            if (all) next.delete(id)
                            else next.add(id)
                            return next
                          })
                          setOpen((prev) => {
                            const next = new Set(prev)
                            for (const f of targets) all ? next.delete(targetKey(f)) : next.add(targetKey(f))
                            return next
                          })
                        }}
                      >
                        {all ? 'Collapse features' : 'Expand features'}
                      </button>
                    )}
                  </div>
                )}
                {required.map(feature)}
                {support.length > 0 && (
                  <>
                    <button
                      className="support-toggle"
                      aria-expanded={showingSupport}
                      onClick={() => setSupportOpen((v) => toggle(v, id))}
                    >
                      <ChevronRight size={16} />
                      Supporting work · {support.length} features · {supportingOrders.size} WOs
                    </button>
                    {showingSupport && support.map(feature)}
                  </>
                )}
                {proposals.map(feature)}
              </div>
            )}
          </section>
        )
      })}
    </div>
  )
}
