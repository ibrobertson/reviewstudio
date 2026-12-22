import { OrderLink } from './OrderLink'
import { WorkOrderHeading } from './WorkOrderCard'
import { ProductionPlans, RelatedDocuments } from './DocumentLibrary'
import { RoadmapEditor } from './RoadmapEditor'
import { RoadmapAssignment, type Assignment } from './RoadmapAssignment'
import { RoadmapHistory, decisionLabels } from './RoadmapHistory'
import { WorkOrderBrief } from './WorkOrderBrief'
import { useEffect, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  ChevronRight,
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
  open: (id: string) => void
  visit: (f: Focus) => void
  destination?: Target
  back?: () => void
  showBoard: () => void
}

const intentKey = () => Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-')

function Decision({ target, url, reload }: { target: Target; url: string; reload: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [intent, setIntent] = useState<{ decision: keyof typeof decisionLabels; key: string }>()
  const [evidence, setEvidence] = useState('')
  const [proof, setProof] = useState<Record<string, string>>({})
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
          check_evidence: Object.fromEntries(Object.entries(proof).filter(([, v]) => v.trim())),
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
    setProof({})
    setEvidence('')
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
              className="plan-editor"
              onSubmit={(e) => {
                e.preventDefault()
                submit()
              }}
            >
              <b>
                {target.title} · Revision {target.revision}
              </b>
              {target.criteria.map((c, i) => (
                <label key={i}>
                  Criterion {i + 1} · {c}
                  <textarea
                    rows={2}
                    placeholder="Optional evidence for this criterion"
                    value={proof[i + 1] || ''}
                    onChange={(e) => {
                      setProof({ ...proof, [i + 1]: e.target.value })
                      setIntent({ ...intent, key: intentKey() })
                    }}
                  />
                </label>
              ))}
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

export function RoadmapView({
  index,
  url,
  isDirector,
  reload,
  visit,
  open: openReview,
  destination,
  back,
  showBoard,
}: Props) {
  const { plan, items, features, byId, dept, links } = index
  const milestones = items.filter((t) => t.kind === 'milestone')
  const [editor, setEditor] = useState<{ parent?: Target; target?: Target }>()
  const [history, setHistory] = useState<Target>()
  const [assignment, setAssignment] = useState<Assignment>()
  const [brief, setBrief] = useState<Target>()
  const [notice, setNotice] = useState('')
  useEffect(() => {
    if (!notice) return
    const timer = window.setTimeout(() => setNotice(''), 4500)
    return () => window.clearTimeout(timer)
  }, [notice])
  const [supportOpen, setSupportOpen] = useState(new Set<string>())
  const { all: totals, assigned, unassigned } = plan.coverage
  const canEdit = plan.production.can_author_orders
  const current = plan.priority?.current_milestone
  const currentPosition = milestones.findIndex((m) => m.item_id === current)
  const [opened, setOpen] = useState(new Set<string>())
  const [selection, setSelection] = useState<string>()
  const selected = selection === 'all' ? undefined : milestones.find(m => m.item_id === (selection || current))
  const [expanded, setExpanded] = useState(new Set([current || milestones[0]?.item_id]))
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  useEffect(() => {
    if (!destination) return
    setSelection(destination.milestone_id)
    if (destination.supporting) setSupportOpen((v) => new Set([...v, destination.milestone_id]))
    setExpanded((v) => new Set([...v, destination.milestone_id]))
    setOpen((v) => new Set([...v, targetKey(destination)]))
    const frame = requestAnimationFrame(() =>
      document.getElementById(targetKey(destination))?.scrollIntoView({ block: 'start' }),
    )
    return () => cancelAnimationFrame(frame)
  }, [destination])

  function saved(message: string) {
    setNotice(message)
    setError('')
    reload()
  }

  async function confirmPlan(t: Target, link?: Link) {
    if (busy) return
    const label = link ? link.wo + ' for ' + t.item_id : t.item_id + ' · ' + t.title
    if (!confirm('Confirm ' + label + ' in ' + t.milestone_id + '? Acceptance is a separate owner decision.')) return
    const change = link
      ? {
          feature_id: t.item_id,
          milestone_id: t.milestone_id,
          wo: link.wo,
          expected_version: link.version,
          expected_revision: t.revision,
        }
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
          expected_decision_version: t.decision_version,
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
        <div className="plan-scope">
          <MarkdownView text={t.outcome_md} />
          <div className="plan-tools">
            {canEdit && <button onClick={() => setEditor({ target: t })}>Edit {t.kind}</button>}
            <button onClick={() => setHistory(t)}>History</button>
          </div>
        </div>
        <details className="criteria">
          <summary><ChevronRight size={15} />
            {t.kind === 'feature' ? 'Acceptance criteria' : 'Milestone exit criteria'} · {t.criteria.length}
            <span>{t.decision ? decisionLabels[t.decision] : 'Owner decision'}</span>
          </summary>
          <div className="proof">
            <div>
              <b>{t.kind === 'feature' ? 'Acceptance criteria' : 'Exit criteria'}</b>
              <ol className="plan-checks">
                {t.criteria.map((c, i) => (
                  <li key={i}>
                    <MarkdownView text={c} />
                    {t.check_evidence[i + 1] && (
                      <div className="check-proof">
                        <b>Evidence</b>
                        <MarkdownView text={t.check_evidence[i + 1]} />
                      </div>
                    )}
                  </li>
                ))}
              </ol>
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
        </details>
      </>
    )
  }

  function orderRow(wo: string, f?: Target, proposal?: Link) {
    const o = byId.get(wo)
    if (!o) return <p key={wo}>{wo} · Unavailable</p>
    return (
      <div className="road-order" key={wo}>
        <WorkOrderHeading variant="roadmap" id={wo} title={o.title}
          onClick={() => visit(f ? { feature: f, wo } : { wo })}
          label={'Open ' + wo + ' in Production'}
          status={<Status o={o} />}
          meta={<>
            <Ownership o={o} />
            <span className="department"><Layers size={14} />{dept(o)}</span>
          </>}
        />
        <div className="plan-tools">
          {!f &&
            o.review.live
              .filter((r) => r.status === 'needs_review')
              .map((r) => (
                <button key={r.id} onClick={() => openReview(r.id)}>
                  Review {r.round_label || wo}
                </button>
              ))}
          {canEdit && !proposal && (o.source === 'import' || o.source === 'reviewstudio') && (
            <button
              aria-label={(f ? 'Manage links for ' : 'Assign ') + wo}
              onClick={() => setAssignment({ order: o, source: f, index })}
            >
              {f ? 'Manage links' : 'Assign'}
            </button>
          )}
          {proposal?.state === 'proposed' && f?.state === 'confirmed' && canEdit && (
            <button className="button" disabled={busy} onClick={() => confirmPlan(f, proposal)}>
              Confirm link
            </button>
          )}
        </div>
      </div>
    )
  }

  function feature(f: Target) {
    const key = targetKey(f),
      open = opened.has(key)
    const direct = links(f)
    const confirmed = direct.filter(l => l.state === 'confirmed' && f.state === 'confirmed'
      && milestones.some(m => m.item_id === f.milestone_id && m.state === 'confirmed'))
    const pending = direct.filter((l) => !confirmed.includes(l))
    const { done, total, open: outstanding } = f.work_orders
    const reviews = confirmed.flatMap(({ wo }) => {
      const order = byId.get(wo)
      return order
        ? order.review.live.filter((r) => r.status === 'needs_review').map((r) => ({ ...r, wo, title: order.title }))
        : []
    })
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
            {total ? done + ' of ' + total + ' WOs done' : 'No confirmed work orders'}
            {blocked > 0 && <span className="blocked-count"> · {blocked} blocked</span>}
            {reviews.length > 0 && ' · ' + reviews.length + ' awaiting review'}
            {pending.length > 0 && ' · ' + pending.length + ' proposed'}
          </span>
          <span className={'badge ' + (f.decision === 'accepted' ? 'mint' : f.decision ? 'red' : f.supporting ? 'gray' : 'gold')}>
            {f.decision ? decisionLabels[f.decision] : f.state === 'proposed' ? 'Proposed'
              : f.supporting ? 'Supporting' : 'Pending acceptance'}
          </span>
        </button>
        {open && (
          <div className="f-body">
            {checks(f)}
            <RelatedDocuments plan={plan} ids={[f.item_id]} />
            {reviews.length > 0 && (
              <div className="review-queue">
                <strong>{reviews.length} awaiting review</strong>
                {reviews.map((r) => (
                  <div key={r.id} className="review-jump">
                    <OrderLink wo={r.wo} />
                    <button onClick={() => openReview(r.id)}>
                      {r.title} {r.round_label && ' · ' + r.round_label}
                      <ArrowRight size={14} />
                    </button>
                  </div>
                ))}
              </div>
            )}
            {[...blockers(index, confirmed)].map(([wo, parents]) => {
              const o = byId.get(wo)!
              return (
                <div className="dependency" key={wo}>
                  <div>
                    <span>
                      <GitFork size={15} />
                      <OrderLink wo={wo} /> blocks {[...parents].map(id => <OrderLink key={id} wo={id} />)}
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
            {(direct.length > 0 || (canEdit && f.state === 'confirmed')) && (
              <div className="f-links">
                <b>
                  Work orders · {outstanding} open · {done} done
                </b>
                <div className="plan-tools">
                  {canEdit && f.state === 'confirmed' && <button onClick={() => setBrief(f)}>New work order</button>}
                  {confirmed.length > 0 && (
                    <button onClick={() => visit({ feature: f })}>
                      Open in Production <ArrowRight size={15} />
                    </button>
                  )}
                </div>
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
          <strong title="Shared work orders count once per milestone and once overall.">{totals.total} work orders</strong>
          <span>
            {totals.done} done · {totals.open} open
          </span>
          <span>{assigned.total} linked to features</span>
          <ProductionPlans plan={plan} />
        </div>
        <details>
          <summary>
            <ChevronRight />
            Unassigned ({unassigned.length})
          </summary>
          <p className="hint">
            {unassigned.length
              ? canEdit
                ? 'Choose Assign to link a work order to a confirmed feature.'
                : 'These work orders have no confirmed feature link.'
              : 'All work orders have confirmed links.'}
          </p>
          {unassigned.map((wo) => orderRow(wo))}
        </details>
      </section>
      {notice && (
        <div className="plan-notice" role="status">
          {notice}
          <button onClick={() => setNotice('')}>Dismiss</button>
        </div>
      )}
      {history && <RoadmapHistory url={url} target={history} close={() => setHistory(undefined)} />}
      {assignment && (
        <RoadmapAssignment
          {...assignment}
          url={url}
          close={() => setAssignment(undefined)}
          saved={(msg) => {
            setAssignment(undefined)
            saved(msg)
          }}
        />
      )}
      {brief && (
        <WorkOrderBrief
          project={plan.project}
          wo=""
          initialTarget={brief}
          targets={items.filter((t) => t.state === 'confirmed')}
          departments={plan.production.departments}
          open={openReview}
          close={() => setBrief(undefined)}
          saved={(wo) => {
            setBrief(undefined)
            saved(wo + ' created and ready for checkout.')
          }}
        />
      )}
      {editor && (
        <RoadmapEditor
          url={url}
          items={plan.items}
          {...editor}
          close={() => setEditor(undefined)}
          saved={(id, supporting) => {
            setSelection(id)
            setExpanded((v) => new Set([...v, id]))
            if (supporting) setSupportOpen((v) => new Set([...v, id]))
            setEditor(undefined)
            saved(editor.target ? 'Saved a new revision of ' + editor.target.title : 'Plan updated for ' + id)
          }}
        />
      )}
      <div className="road-label">
        <h2>Milestones</h2>

        {canEdit && (
          <button className="button" onClick={() => setEditor({})}>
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
      {milestones.length > 1 && <div className="milestone-jumps" role="group" aria-label="Choose a milestone">
        <button className="button" aria-pressed={!selected} onClick={() => setSelection('all')}>All milestones</button>
        {milestones.map(m => <button key={m.item_id} className="button" title={m.title}
          aria-pressed={selected?.item_id === m.item_id}
          onClick={() => {
            setSelection(m.item_id)
            setExpanded(prev => new Set([...prev, m.item_id]))
          }}>{m.item_id}{m.item_id === current && ' · Current'}</button>)}
      </div>}
      {milestones.map((m, position) => {
        if (selected && m !== selected) return null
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
        const accepted = required.filter(f => f.decision === 'accepted').length
        const showingSupport = supportOpen.has(id)
        const proposals = targets.filter((f) => !scope.includes(f))
        const official = scope.flatMap(links).filter((l) => l.state === 'confirmed')
        const all = (!support.length || showingSupport) && targets.every((f) => opened.has(targetKey(f)))
        return (
          <section key={id} id={targetKey(m)} className={'milestone' + (active ? ' current' : '')}>
            <button className="m-title" aria-expanded={open} onClick={() => setExpanded((v) => toggle(v, id))}>
              <ChevronRight size={17} />
              <span className="m-code">{id}</span>
              <strong>{m.title}</strong>
              {!open && m.work_orders.total > 0 && (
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
                <div className="milestone-summary">
                  <div>{checks(m)}</div>
                  <div className="milestone-progress">
                    <b>Work orders</b>
                    <span>{m.work_orders.done} of {m.work_orders.total} done</span>
                    <progress aria-label={id + ' work orders done'} value={m.work_orders.done} max={m.work_orders.total || 1} />
                    <b>Owner acceptance</b>
                    <span>{required.length ? accepted + ' of ' + required.length + ' required features accepted' : 'No required features'}</span>
                  </div>
                </div>
                <RelatedDocuments plan={plan} ids={[m.item_id]} />
                {(targets.length > 0 || canEdit) && (
                  <div className="feature-controls">
                    <span><b>Required features · {required.length}</b>
                      {official.length > 0 && ' · ' + blockers(index, official).size + ' blockers across this milestone'}
                    </span>
                    {canEdit && m.state === 'confirmed' && (
                      <button onClick={() => setEditor({ parent: m })}>Add feature</button>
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
                {proposals.length > 0 && <h3 className="proposal-label">Proposed features · {proposals.length}</h3>}
                {proposals.map(feature)}
              </div>
            )}
          </section>
        )
      })}
    </div>
  )
}
