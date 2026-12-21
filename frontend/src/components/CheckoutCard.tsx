import { useEffect, useState } from 'react'
import { AlertTriangle, Bot, Check, ChevronRight, CircleCheck, Clock3, Ellipsis, FileText, Folder,
  GitBranch, GitMerge, Layers, RotateCcw, Send, UserRound } from 'lucide-react'
import { api } from '../api'
import type { ClaimItem } from '../types'
import { Modal } from './Modal'
import './checkout.css'

export type Checkout = ClaimItem & {
  review_id: string
  review_status: string | null
  round_label?: string
  title: string
  responder: string | null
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

function agentLabel(c: Checkout) {
  if (c.claimed_by_key_id == null && !c.agent_name) return 'Human checkout'
  const labels = [c.agent_name, c.agent_key_name].map(s => s?.trim() || '')
  const reported = labels.find(s => /.+ on .+/i.test(s) && !/^producer on /i.test(s))
  return reported?.replace(/^producer \((.+)\) on /i, '$1 on ')
    || labels.find(s => s && !/^(producer( on .+)?|agent key)$/i.test(s)) || 'Not reported'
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

function progress(c: Checkout, locked: boolean) {
  if (locked) return {step:3, label:'Merging', tone:'blue', icon:GitMerge}
  if (c.review_status === 'changes_requested') return {step:2, label:'Changes requested', tone:'amber', icon:RotateCcw}
  if (c.state !== 'in_review') return {step:0, label:'Checked out', tone:'blue', icon:Clock3}
  if (c.review_status === 'approved') return {step:2, label:'Approved', tone:'green', icon:CircleCheck}
  const label = ({answered:'Answered', pow_wow:'Pow Wow', superseded:'Superseded'} as Record<string,string>)[c.review_status || '']
  return {step:1, label:label || 'In review', tone:'blue', icon:Send}
}

function Tracker({status}: {status: ReturnType<typeof progress>}) {
  const {step, label, tone} = status
  const revise = label === 'Changes requested'
  const names = ['Checked out', step === 1 && label !== 'In review' ? label : 'Submitted',
    revise ? 'Revise' : 'Approved', step === 3 ? 'Merging' : 'Merged']
  const icons = [UserRound, Send, revise ? RotateCcw : Check, GitMerge]
  const current = (step+1)+' of 4 · '+names[step]
  return <span className="co-track" role="img" aria-label={current+'. '+label+'. '+names.join(', ')} data-step={current}>
    {names.map((name,i) => {
      const Icon = i < step ? Check : icons[i]
      return <span key={i} className={i < step ? 'done' : i === step ? 'current '+tone : ''}>
        <i><Icon size={12}/></i><span>{name}</span>
      </span>
    })}
  </span>
}

function Reservations({c}: {c: Checkout}) {
  return <div className="co-reservations">
    <div>Branch<code><GitBranch size={14}/>{c.branch || 'No branch assigned'}</code></div>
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
  const manage = c.can_manage && !locked
  const person = people.find(p => recipientId(p) === recipient)
  const id = c.work_order || c.target_id
  const title = c.title || (c.target_type === 'ticket' ? 'Ticket' : 'Work order')
  const review = c.review_id || (c.target_type === 'review' ? c.target_id : '')
  const agent = agentLabel(c)
  const status = progress(c, locked)
  const minutes = c.state === 'active' ? Math.ceil(c.remaining_seconds/60) : null
  const expiring = minutes !== null && minutes <= 60
  const failure = c.latest_failure
  const close = () => { setDialog(null); setRecipient('') }
  // A refreshed assignment invalidates any open transfer or release confirmation.
  useEffect(close, [c.claimed_by_user_id, c.claimed_by_key_id, manage])
  const actions = <div className="co-actions">
    <button className="btn" onClick={() => { if (review) { close(); open(review) } else setDialog('details') }}>Open</button>
    {manage && <>
      <button className="btn" disabled={busy} onClick={() => setDialog('transfer')}>Transfer</button>
      <button className="btn co-release" disabled={busy} onClick={() => setDialog('release')}>Release</button>
    </>}
  </div>
  const fields = <span className="co-fields">
    <span><small>Checked out by</small><span><UserRound size={15}/>{c.claimed_by_name}</span></span>
    <span><small>Agent</small><span><Bot size={15}/>{agent}</span></span>
    <span><small>Department</small><span><Layers size={15}/>{department}</span></span>
  </span>
  const stamp = <Timestamp c={c}/>
  const warnings = <>
    {failure && <span className="co-warning"><AlertTriangle size={14}/>Listener failed</span>}
    {expiring && <span className="co-warning">{minutes} min left</span>}
  </>
  const notes = <>
    {c.ticket_author && <p>Submitted by {c.ticket_author}</p>}
    {c.note && <p>{c.note}</p>}
    {failure && <div className="delivery-error">
      <strong>Last listener run failed</strong> {failure.error_summary || 'Inspect the listener worktree before retrying.'}
      {failure.error_detail && failure.error_detail !== failure.error_summary &&
        <details><summary>Listener error log</summary><pre>{failure.error_detail}</pre></details>}
    </div>}
  </>
  return <article className={'checkout-card '+(expanded ? 'expanded' : 'compact')} aria-label={id+' · '+title}>
    <button className="co-heading" onClick={toggle} aria-expanded={expanded} aria-label={(expanded?'Collapse ':'Expand ')+id+' · '+title}>
      <span className="co-id"><ChevronRight size={17}/>{id}</span>
      {expanded && stamp}
      <span className="co-title">{title}{expanded && c.round_label && <small>{c.round_label}</small>}</span>
      {expanded ? <Tracker status={status}/> :
        <span className={'co-status '+status.tone}><status.icon size={14}/>{status.label}</span>}
      {!expanded && <span className="co-sub">{fields}{warnings}{stamp}</span>}
    </button>
    {!expanded ? <button className="co-more" aria-label={'Actions for '+id} aria-haspopup="dialog" onClick={() => setDialog('menu')}><Ellipsis size={19}/></button> :
    <>
      {fields}
      {(c.ticket_author || c.note || failure || c.responder || minutes !== null) && <div className="co-info">
        {c.responder && <span>{status.label} · {c.responder}</span>}
        {minutes !== null && <span className={expiring ? 'co-warning' : ''} title={new Date(c.expires_at).toLocaleString()}>
          {minutes} min left</span>}
        {notes}
      </div>}
      <div className="co-foot">
        <button className="co-paths" aria-expanded={paths} onClick={() => setPaths(v=>!v)}>
          <ChevronRight size={15}/>Branch &amp; {c.paths.length} reserved {c.paths.length===1?'path':'paths'}
        </button>
        {actions}
      </div>
      {paths && <Reservations c={c}/>}
    </>}
    {dialog && <Modal open onClose={close} maxWidth={480} modalClassName="checkout-dialog"
      title={{menu:'Checkout actions', details:'Checkout details', transfer:'Transfer checkout', release:'Release checkout #'+c.id+'?'}[dialog]}>
      <strong>{id} · {title}</strong>
      <p>{c.claimed_by_name} · {agent} · {department}</p>
      {dialog === 'menu' && actions}
      {dialog === 'details' && <>
        <p>{status.label} · {stamp}</p>
        {minutes !== null && <p>Expires {new Date(c.expires_at).toLocaleString()}</p>}
        {notes}<Reservations c={c}/>
      </>}
      {dialog === 'transfer' && manage && <>
        <label>Assign to
          <select autoFocus value={recipient} onChange={e=>setRecipient(e.target.value)}>
            <option value="">Choose a person or agent</option>
            {people.map(p=><option key={recipientId(p)} value={recipientId(p)}>{p.label}</option>)}
          </select>
        </label>
        <div className="co-actions">
          <button className="btn" onClick={close}>Cancel</button>
          <button className="btn primary" disabled={!person || busy} onClick={()=>{
            if (person) { close(); run(()=>api.reassignClaim(c.id,person.user_id,'',person.key_id)) }
          }}>Transfer</button>
        </div>
      </>}
      {dialog === 'release' && manage && <>
        <p>Release this checkout and its reserved paths?</p>
        <div className="co-actions">
          <button className="btn" autoFocus onClick={close}>Cancel</button>
          <button className="btn co-release" disabled={busy} onClick={()=>{ close(); run(()=>api.releaseClaim(c.id)) }}>Release</button>
        </div>
      </>}
    </Modal>}
  </article>
}
