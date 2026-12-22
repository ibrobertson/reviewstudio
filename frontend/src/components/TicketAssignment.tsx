import { useState } from 'react'
import type { TicketItem } from '../types'
import { req } from '../api'
import { errorMessage } from '../utils'
import type { Recipient } from './CheckoutCard'
import { holderLabel } from './CheckoutTag'
import { Modal } from './Modal'

const recipientId = (r: Recipient) => r.user_id + ':' + r.key_id

export function TicketAssignment({ ticket, onAssigned }: {
  ticket: TicketItem
  onAssigned: (message: string) => void
}) {
  const [open, setOpen] = useState(false)
  const [people, setPeople] = useState<Recipient[]>([])
  const [selection, select] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const url = '/api/tickets/' + encodeURIComponent(ticket.id)
  const person = people.find(p => recipientId(p) === selection)
  const claim = ticket.active_claim
  if (claim) return <div className="row-meta">Assigned to {holderLabel(claim)}{claim.agent_name && ' · ' + claim.agent_name}</div>
  if (ticket.status === 'filed') return null
  if (!ticket.can_assign) return <span className="pill amber">Awaiting assignment</span>

  async function show() {
    setOpen(true)
    setBusy(true)
    setError('')
    setPeople([])
    select('')
    try {
      const result = await req<{ people: Recipient[] }>(url + '/assignees')
      setPeople(result.people)
    } catch (ex) {
      setError(errorMessage(ex))
    } finally {
      setBusy(false)
    }
  }

  async function assign() {
    if (!person || busy) return
    setBusy(true)
    setError('')
    try {
      await req(url + '/assign', { method: 'POST', body: JSON.stringify({
        user_id: person.user_id, key_id: person.key_id,
      }) })
      setOpen(false)
      onAssigned('Ticket assigned to ' + person.label)
    } catch (ex) {
      setError(errorMessage(ex))
    } finally {
      setBusy(false)
    }
  }

  return <>
    <button className="btn sm primary" onClick={show}>Assign ticket</button>
    <Modal open={open} title="Assign ticket" ariaLabel="Assign ticket" maxWidth={480} busy={busy}
      onClose={() => setOpen(false)} footer={<>
        <button className="btn" disabled={busy} onClick={() => setOpen(false)}>Cancel</button>
        <button className="btn primary" disabled={!person || busy} onClick={assign}>Assign</button>
      </>}>
      <div style={{whiteSpace: 'normal', overflowWrap: 'anywhere'}}>
        <div className="eyebrow">{ticket.id} · {ticket.area}</div>
        <strong>{ticket.title}</strong>
        <p style={{whiteSpace: 'pre-wrap', maxHeight: '28vh', overflow: 'auto'}}>{ticket.details}</p>
      </div>
      <label>Assign to
        <select style={{width: '100%'}} disabled={busy} value={selection} onChange={e => select(e.target.value)}>
          <option value="">Choose a person or producer</option>
          {people.map(p => <option key={recipientId(p)} value={recipientId(p)}>{p.label}</option>)}
        </select>
      </label>
      <p className="muted" style={{whiteSpace: 'normal'}}>This creates a checkout. Choose Human only to keep it out of producer inboxes.</p>
      {error && <p role="alert" style={{whiteSpace: 'normal'}}>{error}</p>}
    </Modal>
  </>
}
