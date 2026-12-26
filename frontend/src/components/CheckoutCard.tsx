import { useEffect, useState } from 'react'
import { AlertTriangle, CheckCheck, ChevronRight, CircleCheck, Clock3, Ellipsis, FileText, Folder,
  GitBranch, GitMerge, RotateCcw, Users } from 'lucide-react'
import { api } from '../api'
import type { ClaimItem } from '../types'
import { Modal } from './Modal'
import { WorkOrderCard, WorkOrderFields } from './WorkOrderCard'

import { checkoutStatuses } from './workStatus'
export { checkoutStatuses }
const checkoutErrors: Record<string, string> = {
  CHECKOUT_NO_REVIEW: 'This checkout is marked in review but has no submission.',
  CHECKOUT_ORDER_MISMATCH: 'The submitted review belongs to another work order.',
  CHECKOUT_REVIEW_MISSING: 'The linked review could not be found.',
  CHECKOUT_REVIEW_STALE: 'The linked review is no longer current. Check the latest round.',
  CHECKOUT_STATUS_UNKNOWN: 'ReviewStudio could not determine the review status.',
}
export type CheckoutStatus = keyof typeof checkoutStatuses

export type Checkout = ClaimItem & {
  checkout_status: CheckoutStatus | null
  error_code?: string | null
  queue_position: number | null
  handoff?: {state: 'locked'|'confirm_stopped'|'ready'; workers: {id: number; version: number; role: string}[]}
  integration_holds?: string[]
  commit_sha: string | null
  merged_commit: string
  review_id: string
  review_status: string | null
  round_label?: string
  title: string
  responder: string | null
  transfer_user_ids?: number[]
  can_transfer?: boolean
  can_manage: boolean
  ticket_author?: string
  recoverable: boolean
  display_dept?: string
  agent_key_name?: string
  updated_at?: string
  latest_failure?: { error_summary?: string; error_detail?: string } | null
}

export type Recipient = {user_id: number; key_id: number | null; label: string}
const recipientId = (p: Recipient) => p.user_id + ':' + p.key_id

export function producerLabel(label: string) {
  const names: Record<string, string> = { claude: 'Claude', codex: 'Codex', agy: 'Agy', antigravity: 'Agy', opencode: 'OpenCode' }
  return label.replace(/^(claude|codex|agy|antigravity|opencode)\b/i, s => names[s.toLowerCase()])
}

export function agentLabel(c: ClaimItem) {
  if (c.claimed_by_key_id == null && !c.agent_name) return 'Human checkout'
  const labels = [c.agent_name, c.agent_key_name].map(s => s?.trim() || '')
  const reported = labels.find(s => /.+ on .+/i.test(s) && !/^producer on /i.test(s))
  const label = reported?.replace(/^producer \((.+)\) on /i, '$1 on ')
    || labels.find(s => s && !/^(producer( on .+)?|agent key)$/i.test(s)) || 'Agent not reported'
  return producerLabel(label)
    .replace(/ on ([a-z])/i, (_, letter) => ' on ' + letter.toUpperCase())
}

function Timestamp({c}: {c: Checkout}) {
  const stamp = c.updated_at || c.heartbeat_at
  const date = new Date(stamp)
  const now = new Date()
  const minutes = Math.floor((now.getTime() - date.getTime()) / 60000)
  const [n, unit] = minutes < 60 ? [minutes, 'minute'] :
    minutes < 1440 ? [Math.floor(minutes / 60), 'hour'] : [Math.floor(minutes / 1440), 'day']
  const age = minutes < 1 ? 'just now' : n + ' ' + unit + (n === 1 ? '' : 's') + ' ago'
  const formatted = date.toLocaleString('en-US', {month:'short', day:'numeric', hour:'numeric', minute:'2-digit',
    year: date.getFullYear() !== now.getFullYear() ? 'numeric' : undefined})
  return <span className="co-time">Checkout #{c.id}{Number.isFinite(minutes) &&
    <> · <time dateTime={stamp} title={date.toLocaleString()}>Updated {formatted} · <span>{age}</span></time></>}
  </span>
}

function Reservations({c}: {c: Checkout}) {
  return <div className="co-reservations">
    <div>Branch<code><GitBranch size={14}/>{c.branch || 'No branch assigned'}</code>
      {(c.merged_commit || c.commit_sha) && <code>Commit {(c.merged_commit || c.commit_sha)?.slice(0,12)}</code>}
    </div>
    <div>Reserved paths ({c.paths.length})
      {!c.paths.length && <code>None reserved</code>}
      {c.paths.map(path => <code key={path}>
        {path.split('/').pop()?.includes('.') ? <FileText size={14}/> : <Folder size={14}/>}{path}
      </code>)}
    </div>
  </div>
}

type Props = {
  c: Checkout
  department: string
  expanded: boolean
  toggle: () => void
  locked: boolean
  busy: boolean
  people: Recipient[]
  open: (id: string) => void
  run: (action: () => Promise<unknown>) => Promise<void>
}

export function CheckoutCard({c, department, expanded, toggle, locked, busy, people, open, run}: Props) {
  const [paths, setPaths] = useState(false)
  const [dialog, setDialog] = useState<'menu'|'details'|'transfer'|'release'|null>(null)
  const [recipient, setRecipient] = useState('')
  const [confirmed, setConfirmed] = useState('')
  const workers = c.handoff?.workers ?? []
  const stopped = Object.fromEntries(workers.map(w => [String(w.id), w.version]))
  const version = JSON.stringify(stopped)
  const needsConfirmation = workers.length > 0 && confirmed !== version
  const warning = workers.length > 0 && <div className="co-worker-check">
    <p>Unfinished work · {workers.map(w => (w.role || 'Worker')+' #'+w.id).join(', ')}</p>
    <label><input type="checkbox" checked={!needsConfirmation}
      onChange={e => setConfirmed(e.target.checked ? version : '')}/>
      I verified that {workers.length === 1 ? 'this worker has' : 'these workers have'} stopped editing.
    </label>
  </div>
  const integrationHold = c.review_status === 'approved' ? c.integration_holds?.join(' ') : ''
  const manage = c.is_active && c.can_manage && !locked
  const person = people.find(p => recipientId(p) === recipient)
  const id = c.work_order || c.target_id
  const title = c.title || (c.target_type === 'ticket' ? 'Ticket' : 'Work order')
  const review = c.review_id || (c.target_type === 'review' ? c.target_id : '')
  const agent = agentLabel(c)
  const status = checkoutStatuses[c.checkout_status || 'stuck'] ?? checkoutStatuses.stuck
  const position = c.queue_position ? ' #' + c.queue_position : ''
  const decision = c.review_status === 'approved' ? 'Approved by' :
    c.review_status === 'changes_requested' ? 'Changes requested by' :
    c.review_status === 'pow_wow' ? 'Pow Wow requested by' : 'Answered by'
  const detail = c.responder ? decision+' '+c.responder : !review ? 'No submission yet' : ''
  const minutes = c.state === 'active' && !c.pool_managed && c.remaining_seconds > 0 ? Math.ceil(c.remaining_seconds/60) : null
  const expiring = minutes !== null && minutes <= 60
  const failure = c.latest_failure
  const close = () => { setDialog(null); setRecipient(''); setConfirmed('') }
  // A refreshed assignment invalidates any open transfer or release confirmation.
  useEffect(close, [c.claimed_by_user_id, c.claimed_by_key_id, manage])
  const actions = <div className="co-actions">
    <button className="btn" onClick={() => { if (review) { close(); open(review) } else setDialog('details') }}>Open</button>
    {manage && <>
      {c.can_transfer !== false && <button className="btn" disabled={busy} onClick={() => setDialog('transfer')}>Transfer</button>}
      <button className="btn co-release" disabled={busy} onClick={() => setDialog('release')}>Release</button>
    </>}
  </div>
  const fields = <WorkOrderFields holder={c.claimed_by_name} agent={agent} department={department}/>
  const stamp = <Timestamp c={c}/>
  const warnings = <>
    {c.error_code && <span className="co-warning">{c.error_code}</span>}
    {failure && <span className="co-warning"><AlertTriangle size={14}/>Listener failed</span>}
    {c.pool_managed && c.state === 'active' && <span className="muted">Idle return · See Production</span>}
    {c.state === 'active' && !c.pool_managed && c.remaining_seconds <= 0 && <span className="muted">Held · Check activity</span>}
    {expiring && <span className="co-warning">{minutes} min left</span>}
  </>
  const notes = <>
    {c.error_code && <p className="co-warning">{checkoutErrors[c.error_code]} <code>{c.error_code}</code></p>}
    {integrationHold && <p className="co-warning">Integration on hold · {integrationHold}</p>}
    {c.ticket_author && <p>Submitted by {c.ticket_author}</p>}
    {c.note && <p>{c.note}</p>}
    {failure && <div className="delivery-error">
      <strong>Last listener run failed</strong> {failure.error_summary || 'Inspect the listener worktree before retrying.'}
      {failure.error_detail && failure.error_detail !== failure.error_summary &&
        <details><summary>Listener error log</summary><pre>{failure.error_detail}</pre></details>}
    </div>}
  </>
  return <WorkOrderCard card={c.card} position={position} id={id} title={title} expanded={expanded} onClick={toggle} stamp={stamp}
    project={c.project_slug} summary={[c.branch && 'Branch · ' + c.branch, c.note].filter(Boolean)}
    subtitle={c.round_label} meta={<>{!c.card && fields}{warnings}{stamp}</>}
    label={(expanded?'Collapse ':'Expand ')+id+' · '+title+' · '+status.label+position}
    status={<span className={'co-status '+status.tone}><status.icon size={14}/>{status.label}{position}</span>}>
    {!expanded ? <button className="co-more" aria-label={'Actions for '+id} aria-haspopup="dialog" onClick={() => setDialog('menu')}><Ellipsis size={19}/></button> :
    <>
      {fields}
      {(c.error_code || integrationHold || c.ticket_author || c.note || failure || detail || minutes !== null) && <div className="co-info">
        {detail && <span>{detail}</span>}
        {minutes !== null && <span className={expiring ? 'co-warning' : ''} title={new Date(c.expires_at).toLocaleString()}>
          {minutes} min left</span>}
        {notes}
      </div>}
      <div className="co-foot">
        {actions}
        <button className="co-paths" aria-expanded={paths} onClick={() => setPaths(v=>!v)}>
          <ChevronRight size={15}/>Branch &amp; {c.paths.length} reserved {c.paths.length===1?'path':'paths'}
        </button>
      </div>
      {paths && <Reservations c={c}/>}
    </>}
    {dialog && <Modal open onClose={close} maxWidth={480} modalClassName="checkout-dialog"
      title={{menu:'Checkout actions', details:'Checkout details', transfer:'Transfer checkout', release:'Release checkout #'+c.id+'?'}[dialog]}>
      <strong>{id} · {title}</strong>
      <p>{c.claimed_by_name} · {agent} · {department}</p>
      {dialog === 'menu' && actions}
      {dialog === 'details' && <>
        <p>{status.label}{position} · {stamp}</p>
        {detail && <p>{detail}</p>}
        {minutes !== null && <p>Expires {new Date(c.expires_at).toLocaleString()}</p>}
        {notes}<Reservations c={c}/>
      </>}
      {dialog === 'transfer' && manage && <>
        {warning}
        <label>Assign to
          <select autoFocus value={recipient} onChange={e=>setRecipient(e.target.value)}>
            <option value="">Choose a person or agent</option>
            {people.map(p=><option key={recipientId(p)} value={recipientId(p)}>{p.label}</option>)}
          </select>
        </label>
        <div className="co-actions">
          <button className="btn" onClick={close}>Cancel</button>
          <button className="btn primary" disabled={!person || busy || needsConfirmation} onClick={()=>{
            if (person) { close(); run(()=>api.reassignClaim(c.id,person.user_id,'',person.key_id,stopped)) }
          }}>Transfer</button>
        </div>
      </>}
      {dialog === 'release' && manage && <>
        <p>Release this checkout and its reserved paths?</p>
        {warning}
        <div className="co-actions">
          <button className="btn" autoFocus onClick={close}>Cancel</button>
          <button className="btn co-release" disabled={busy || needsConfirmation} onClick={()=>{ close(); run(()=>api.releaseClaim(c.id,stopped)) }}>Release</button>
        </div>
      </>}
    </Modal>}
  </WorkOrderCard>
}
