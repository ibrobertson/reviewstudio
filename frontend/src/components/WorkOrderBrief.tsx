import type { Target } from './planning'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { X } from 'lucide-react'
import { MarkdownView } from './MarkdownView'
import { req } from '../api'
import { errorMessage } from '../utils'

type Brief = {
  wo: string; title: string; dept: string; brief_md: string; revision: number; latest_revision: number
  created_at: string; review_ids: string[]; can_edit: boolean; locked_reason: string
}
type Props = {
  targets: Target[]
  initialTarget?: Target
  project: string; wo: string; departments: { id: string; name: string }[]
  close: () => void; saved: (wo: string) => void; open: (id: string) => void
}

export function WorkOrderBrief({ project, wo, departments, targets, initialTarget, close, saved, open }: Props) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [revision, select] = useState<number>()
  const [data, setData] = useState<Brief>()
  const [title, setTitle] = useState('')
  const [milestone, setMilestone] = useState(initialTarget?.milestone_id || '')
  const [feature, setFeature] = useState(initialTarget?.item_id || '')
  const features = targets.filter(t => t.kind === 'feature')
  const milestones = targets.filter(t => t.kind === 'milestone' && features.some(f => f.milestone_id === t.item_id))
  const choices = features.filter(f => f.milestone_id === milestone)
  const [dept, setDept] = useState('')
  const [brief, setBrief] = useState('')
  const [editing, setEditing] = useState(!wo)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const attempt = useRef({ content: '', key: '' })
  const url = '/api/projects/' + encodeURIComponent(project) + '/work-orders' + (wo ? '/' + wo : '')

  useEffect(() => {
    const el = dialog.current!
    el.showModal()
    return () => el.close()
  }, [])
  useEffect(() => {
    if (!wo) return
    const controller = new AbortController()
    setData(undefined)
    setError('')
    req<Brief>(url + (revision ? '?revision=' + revision : ''), { signal: controller.signal })
      .then(d => { if (!controller.signal.aborted) { setData(d); setBrief(d.brief_md) } })
      .catch(e => { if (!controller.signal.aborted) setError(errorMessage(e)) })
    return () => controller.abort()
  }, [wo, revision, url])

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (!editing || busy || (wo && !data?.can_edit)) return
    const payload = wo ? { expected_revision: data!.revision, brief_md: brief } : { title, dept, brief_md: brief, milestone_id: milestone, feature_id: feature }
    const content = JSON.stringify(payload)
    if (attempt.current.content !== content) {
      const key = Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-')
      attempt.current = { content, key }
    }
    setBusy(true)
    setError('')
    try {
      const result = await req<{ wo: string }>(url, { method: wo ? 'PATCH' : 'POST',
        body: JSON.stringify({ ...payload, idempotency_key: attempt.current.key }) })
      saved(result.wo)
    } catch (e) { setError(errorMessage(e)) } finally { setBusy(false) }
  }

  return <dialog ref={dialog} className="modal work-order-brief" aria-labelledby="brief-title"
    onCancel={e => { e.preventDefault(); if (!busy) close() }}>
    <form onSubmit={submit}>
      <div className="modal-head"><strong id="brief-title">{wo || 'New work order'}</strong>
        <button type="button" className="btn ghost sm" aria-label="Close" disabled={busy} onClick={close}><X size={16}/></button>
      </div>
      <div className="modal-body">
        {!wo ? <>
          <label>Work order title<input autoFocus required maxLength={200} value={title} onChange={e => setTitle(e.target.value)}
            placeholder="Give the work a stable, recognizable title" /></label>
          {!milestones.length && <p role="status">Add a confirmed milestone and feature on Roadmap before creating a work order.</p>}
          <label>Milestone<select required value={milestone} onChange={e => { setMilestone(e.target.value); setFeature('') }}>
            <option value="">Select a milestone</option>
            {milestones.map(m => <option key={m.item_id} value={m.item_id}>{m.item_id} · {m.title}</option>)}
          </select></label>
          <label>Feature<select required disabled={!milestone} value={feature} onChange={e => setFeature(e.target.value)}>
            <option value="">Select a feature</option>
            {choices.map(f => <option key={f.item_id} value={f.item_id}>{f.item_id} · {f.title}{f.supporting ? ' (supporting)' : ''}</option>)}
          </select></label>
          <label>Department<select required value={dept} onChange={e => setDept(e.target.value)}>
            <option value="">Select a department</option>
            {departments.map(d => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select></label>
        </> : data ? <>
          <strong>{data.title}</strong>
          <div className="muted">{departments.find(d => d.id === data.dept)?.name || data.dept} · {new Date(data.created_at).toLocaleString()}</div>
          {!editing && <label>Brief revision<select value={data.revision} onChange={e => select(Number(e.target.value))}>
            {Array.from({length: data.latest_revision}, (_, i) => <option key={i} value={data.latest_revision - i}>
              Revision {data.latest_revision - i}{i === 0 ? ' · Current' : ''}</option>)}
          </select></label>}
        </> : !error && <p>Loading brief…</p>}
        {editing ? <label>Work order brief (Markdown)
          <textarea required rows={10} maxLength={100000} value={brief} onChange={e => setBrief(e.target.value)}
            placeholder="Describe the goal, what’s in scope, and how to check the result."/>
        </label> : data && <>
          <MarkdownView className="brief-text" text={data.brief_md} />
          {data.review_ids.map(id => <button key={id} type="button" className="btn sm" onClick={() => { close(); open(id) }}>
            Open review · {id}</button>)}
          {data.locked_reason && <span className="muted">{data.locked_reason}</span>}
        </>}
        {!wo && <span className="muted">ReviewStudio assigns the WO number. The order starts ready for checkout.</span>}
        {error && <p role="alert" className="team-alert">{error}</p>}
      </div>
      <div className="modal-actions">
        <button type="button" disabled={busy} className="btn" onClick={close}>{editing ? 'Cancel' : 'Close'}</button>
        {editing ? <button type="submit" className="btn primary"
          disabled={busy || !brief.trim() || (!wo && (!title.trim() || !dept || !choices.some(t => t.item_id === feature))) || brief === data?.brief_md}>
          {wo ? 'Save revision' : 'Create work order'}</button> : data?.can_edit &&
          <button type="button" className="btn primary" onClick={() => setEditing(true)}>Edit brief</button>}
      </div>
    </form>
  </dialog>
}
