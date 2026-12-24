import { useEffect, useRef, useState, type FormEvent } from 'react'
import { createPortal } from 'react-dom'
import { ArrowLeft, ArrowRight, ChevronRight, CircleCheck, GitBranch, MessagesSquare, Plus, RefreshCw, X } from 'lucide-react'
import { req } from '../api'
import { errorMessage } from '../utils'
import { stamp, type Order } from './planning'
import { orderRoute } from './reviewGroups'
import './departmentRequests.css'

const kinds = {
  consultation: 'Consultation',
  collaboration: 'Collaboration',
  review: 'Review',
  escalation: 'Pow Wow',
}
const help = {
  consultation: 'Ask another team for advice before you continue.',
  collaboration: 'Coordinate a contribution. Link a separate work order if the other department needs to edit files.',
  review: 'Ask a specialist to assess a specific commit. A different commit needs a fresh review.',
  escalation: 'Ask the director to settle a disagreement. Delivery waits for a decision.',
}
const actions = {
  open: 'Send request', reply: 'Reply', resolve: 'Resolve', escalate: 'Call a Pow Wow',
  decide: 'Record decision', return: 'Return to department', cancel: 'Cancel request', reopen: 'Reopen',
}
const states = { open: 'Open', escalated: 'Director needed', resolved: 'Resolved', cancelled: 'Cancelled' }
const verbs = { open: 'Opened', reply: 'Replied', resolve: 'Resolved', escalate: 'Called a Pow Wow',
  decide: 'Decided', return: 'Returned', cancel: 'Cancelled', reopen: 'Reopened' }
type Kind = keyof typeof kinds
type Action = keyof typeof actions
type Entry = {
  action: Action; author: string; version: number; message: string; created_at: string
  related_wo: string; revision: string; result_id?: number
}
export type DepartmentRequest = {
  id: number; wo: string; subject: string; source_dept: string; target_dept: string; role: string
  kind: Kind; state: keyof typeof states; required: boolean; version: number; revision: string
  updated_at: string; actions: Action[]; messages?: Entry[]
}
type Queue = {
  requests: DepartmentRequest[]; names: Record<string, string>; departments: Record<string, string[]>
  can_open?: boolean; can_require?: boolean
}
type Props = {
  project: string; requestId?: number; order?: Order; close: () => void; reload: () => void
}

function label(value: string) {
  return value.replace(/-/g, ' ').replace(/^./, c => c.toUpperCase())
}

export function DepartmentRequests({project, requestId, order, close, reload}: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [selected, select] = useState(requestId)
  const [creating, create] = useState(false)
  const [all, showAll] = useState(!!order)
  const [filter, filterBy] = useState('')
  const [data, setData] = useState<Queue>()
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [tick, refresh] = useState(0)
  const [busy, setBusy] = useState(false)
  const attempt = useRef({content: '', key: ''})
  const [kind, choose] = useState<Kind>('consultation')
  const [target, setTarget] = useState('')
  const [role, setRole] = useState('')
  const [required, requireAnswer] = useState(false)
  const [action, act] = useState<Action>('reply')
  const [message, write] = useState('')
  const [link, setLink] = useState('')
  const [revision, setRevision] = useState('')
  const url = '/api/projects/' + encodeURIComponent(project) + '/production/requests-to-departments'
  const query = new URLSearchParams()
  if (selected) query.set('request_id', String(selected))
  else {
    if (order) query.set('wo', order.wo)
    if (all) query.set('include_closed', 'true')
    if (filter) query.set('department', filter)
  }
  const endpoint = url + '?' + query
  const thread = selected ? data?.requests.find(r => r.id === selected && r.messages) : undefined
  const director = creating && kind === 'escalation'
  const choices = thread?.actions || []
  const selectedAction = choices.includes(action) ? action : choices[0]
  const signoff = selectedAction === 'resolve' && thread?.kind === 'review'
  const name = (id: string) => id ? data?.names[id] || label(id) : 'Director'
  const route = (t: DepartmentRequest) => <span className="dr-route">
    {name(t.source_dept)} <ArrowRight size={13}/> {name(t.target_dept)}{t.role && ' · ' + label(t.role)}
  </span>

  useEffect(() => {
    const el = dialog.current!
    el.showModal()
    return () => el.close()
  }, [])
  useEffect(() => {
    const abort = new AbortController()
    setLoading(true)
    setError('')
    req<Queue>(endpoint, {signal: abort.signal}).then(r => {
      if (!abort.signal.aborted) setData(r)
    }).catch(e => {
      if (!abort.signal.aborted) {setError(errorMessage(e)); setData(undefined)}
    }).finally(() => {if (!abort.signal.aborted) setLoading(false)})
    return () => abort.abort()
  }, [endpoint, tick])

  function go(id?: number) {
    select(id)
    create(false)
    write('')
    setRevision('')
    setLink('')
    setError('')
    act('reply')
    attempt.current = {content: '', key: ''}
    refresh(t => t+1)
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (busy || loading || !message.trim()) return
    const body = {
      project, message: message.trim(), related_wo: link.trim(),
      ...(creating && order ? {
        action: 'open', wo: order.wo, kind, required: director || required,
        target_dept: director ? '' : target, role: director ? '' : role,
      } : {
        action: selectedAction, request_id: selected, expected_version: thread?.version,
        revision: signoff ? revision.trim() : '',
      }),
    }
    const content = JSON.stringify(body)
    if (attempt.current.content !== content) {
      attempt.current = {content, key: Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-')}
    }
    setBusy(true)
    setError('')
    try {
      const answer = await req<{request_id: number}>(url, {
        method: 'POST', body: JSON.stringify({...body, idempotency_key: attempt.current.key}),
      })
      go(answer.request_id)
      reload()
    } catch (err) {
      setError(errorMessage(err))
    } finally { setBusy(false) }
  }

  const roleChoices = (data?.departments[target] || []).filter(r => r !== 'producer')
  const open = data?.requests.filter(r => ['open','escalated'].includes(r.state)).length || 0
  const list = !selected && !creating
  const begin = () => {
    choose('consultation'); setRole(''); setTarget(''); requireAnswer(false); create(true); setError('')
  }
  const badge = (t: DepartmentRequest) => <span className={'dr-badge '+t.state}>
    {states[t.state]}{t.required && t.state === 'open' && ' · Required'}
  </span>
  const orderLink = (wo: string) => <a href={orderRoute(project, wo)?.href} target="_blank" rel="noopener">{wo}</a>
  return createPortal(<dialog ref={dialog} className="dr-dialog" aria-label="Department requests"
      onCancel={e => {e.preventDefault(); if (!busy) close()}}>
    <header>
      {list ? <MessagesSquare size={21}/> :
        <button className="btn ghost" disabled={busy} aria-label="Back to requests" onClick={() => go()}><ArrowLeft size={17}/></button>}
      <div><small>{project}{order && ' / '+order.wo}</small>
        <h2>{creating ? 'Ask a department' : selected ? 'Request #'+selected : 'Department requests'}</h2>
      </div>
      {!creating && <button className="btn ghost" title="Refresh discussion" aria-label="Refresh discussion"
        disabled={busy || loading} onClick={() => refresh(t => t+1)}><RefreshCw size={15}/></button>}
      <button className="btn ghost" disabled={busy} aria-label="Close requests" onClick={close}><X size={18}/></button>
    </header>
    <div className="dr-body">
      {order && !thread && <strong>{order.title}</strong>}
      {list && <>
        <div className="dr-tools">
          <select value={filter} onChange={e => filterBy(e.target.value)} aria-label="Receiving department">
            <option value="">All departments</option>
            {Object.keys(data?.departments || {}).map(d => <option value={d} key={d}>{name(d)}</option>)}
          </select>
          <label className="dr-check"><input type="checkbox" checked={all} onChange={e => showAll(e.target.checked)}/> Include closed</label>
          {order && data?.can_open && <button className="btn primary" onClick={begin}><Plus size={15}/> New request</button>}
        </div>
        {!loading && data && (data.requests.length ? <>
          <small>{open} open · {data.requests.length} shown</small>
          <div className="dr-list">{data.requests.map(t =>
            <button key={t.id} onClick={() => go(t.id)}>
              <span><span className="dr-tools"><b>{t.wo} · {kinds[t.kind]}</b>{badge(t)}</span>
                <span className="dr-subject">{t.subject}</span>
                {route(t)}
              </span><ChevronRight size={16}/>
            </button>)}</div>
        </> : <div className="dr-empty"><CircleCheck size={24}/>
          <strong>{all ? 'No requests here yet' : 'No open requests'}</strong>
          <span>{order ? 'Keep questions, contributions and decisions with this work order.' :
            'Open a work order in Production to ask another department for input.'}</span>
        </div>)}
      </>}
      {loading && <p role="status">Loading discussion…</p>}
      {thread && <section>
        <div className="dr-tools"><strong>{orderLink(thread.wo)} · {kinds[thread.kind]}</strong>{badge(thread)}</div>
        {route(thread)}
        <ol>{thread.messages!.map(m => <li key={m.version}>
          <div className="dr-tools"><b>{m.author}</b><small>{verbs[m.action]} · {stamp(m.created_at)}</small></div>
          <p>{m.message}</p>
          {m.related_wo && <span>Linked work · {orderLink(m.related_wo)}</span>}
          {m.revision && <code><GitBranch size={13}/> {m.revision}</code>}
          {m.result_id && <small>Specialist result #{m.result_id}</small>}
        </li>)}</ol>
      </section>}
      {(creating || (thread && choices.length > 0)) && <form onSubmit={submit}>
        {creating ? <>
          <label>Request type<select value={kind} onChange={e => choose(e.target.value as Kind)}>
            {(Object.keys(kinds) as Kind[]).map(k => <option value={k} key={k} disabled={k === 'escalation' && !data?.can_require}>{kinds[k]}</option>)}
          </select></label>
          <p>{help[kind]}</p>
          {!director && <>
            <div className="dr-pair">
              <label>To department<select value={target} required onChange={e => {setTarget(e.target.value);setRole('')}}>
                <option value="">Choose a team</option>
                {Object.keys(data?.departments || {}).filter(d => d !== order?.dept)
                  .map(d => <option key={d} value={d}>{name(d)}</option>)}
              </select></label>
              <label>Specialist<select value={role} disabled={!roleChoices.length} onChange={e => setRole(e.target.value)}>
                <option value="">Any team member</option>
                {roleChoices.map(r => <option key={r} value={r}>{label(r)}</option>)}
              </select></label>
            </div>
            {data?.can_require && <label className="dr-check"><input type="checkbox" checked={required}
              onChange={e => requireAnswer(e.target.checked)}/> Require a response before delivery and merge</label>}
          </>}
        </> : <>
          <label>Action<select value={selectedAction} onChange={e => act(e.target.value as Action)}>
            {choices.map(a => <option value={a} key={a}>{a === 'resolve' && thread?.kind === 'review' ? 'Sign off commit' : actions[a]}</option>)}
          </select></label>
          {selectedAction === 'escalate' && <p>Delivery will wait for a decision from the director.</p>}
          {selectedAction === 'cancel' && <p>Cancel this request and release its hold. Record the reason below.</p>}
          {signoff && <label>Reviewed Git commit<input value={revision} required pattern="[0-9a-fA-F]{40}([0-9a-fA-F]{24})?"
            onChange={e => setRevision(e.target.value)} placeholder="Full commit SHA"/></label>}
        </>}
        <label>{creating ? 'What do you need?' : 'Message'}<textarea rows={3} required maxLength={4000}
          value={message} onChange={e => write(e.target.value)} placeholder="Include enough detail for the other team to act."/></label>
        <label>Related work order (optional)<input placeholder="WO-123" value={link} onChange={e => setLink(e.target.value)}
          pattern="[Ww][Oo]-[0-9]+" maxLength={40}/></label>
        <small>Shared with the participating teams and project leads. File permissions stay the same.</small>
        <button className="btn primary" disabled={busy || loading || !message.trim()}>
          {busy ? 'Sending…' : creating ? actions.open : signoff ? 'Sign off commit' : actions[selectedAction]}</button>
      </form>}
      {error && <div role="alert">{error}</div>}
    </div>
  </dialog>, document.body)
}
