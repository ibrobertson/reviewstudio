import { useEffect, useMemo, useState } from 'react'
import { createPortal } from 'react-dom'
import { ArrowLeft, BookOpen, ChevronRight, FileText, Plus, Search } from 'lucide-react'
import { req } from '../api'
import { errorMessage } from '../utils'
import { stamp, type Index, type Focus, type Target, type Plan } from './planning'
import { Modal } from './Modal'
import { MarkdownView, extractMarkdownHeadings } from './MarkdownView'
import './documents.css'

const labels = {
  published: 'In effect',
  pending_approval: 'Pending approval',
  accepted: 'Accepted',
  changes_requested: 'Changes requested',
  reopened: 'Reopened',
}
const kinds = new Map(
  Object.entries({
    'game-brief': 'Game brief',
    design: 'Design',
    art: 'Art',
    audio: 'Audio',
    systems: 'Engineering',
    qa: 'QA',
    production: 'Production',
    'production-plan': 'Production plan',
    reference: 'Reference',
  }),
)
const kindName = (k: string) => kinds.get(k) || k
const newKey = () => Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-')
type Edition = {
  producer_label?: string | null
  revision: number
  title: string
  created_at: string
  approval_status: keyof typeof labels
  decision_version: number
}
export type DocumentEntry = Edition & { document_id: string; kind: string; item_ids: string[]; work_orders: string[] }
type Detail = DocumentEntry & {
  body_md: string
  latest_revision: number
  history: Edition[]
  author: string | null
  via_agent: boolean
  original_commit: string | null
  decisions: {
    version: number
    decision: keyof typeof labels
    author: string
    decided_at: string
    evidence_md: string
  }[]
}
type Props = {
  project: string
  index: Index
  isDirector: boolean
  reload: () => void
  visit: (focus: Focus) => void
  goRoadmap: (t: Target) => void
}
const hashFor = (id: string) => '#' + new URLSearchParams({ doc: id })
const currentId = () => new URLSearchParams(location.hash.slice(1)).get('doc') || ''
const address = (project: string, id: string) =>
  '/?' + new URLSearchParams({ project, view: 'documents' }) + hashFor(id)

export function ProductionPlans({ plan }: { plan: Plan }) {
  return plan.documents.filter((d) => d.kind === 'production-plan').map((d) => (
    <a key={d.document_id} href={address(plan.project, d.document_id)}>
      {d.title} · v{d.revision} · {labels[d.approval_status]}
    </a>
  ))
}

export function RelatedDocuments({ plan, ids, wo }: { plan: Plan; ids: string[]; wo?: string }) {
  const docs = plan.documents.filter(
    (d) => (wo && d.work_orders.includes(wo)) || d.item_ids.some((i) => ids.includes(i)),
  )
  if (!docs.length) return null
  return (
    <details className="doc-related">
      <summary>
        {docs.length} related document{docs.length > 1 ? 's' : ''}
      </summary>
      {docs.map((d) => (
        <a key={d.document_id} href={address(plan.project, d.document_id)}>
          <FileText size={14} />
          {d.title} · v{d.revision} · {labels[d.approval_status]}
        </a>
      ))}
    </details>
  )
}

function Status({ entry }: { entry: Edition }) {
  return <span className={'doc-status ' + entry.approval_status}>{labels[entry.approval_status]}</span>
}

export function DocumentLibrary(props: Props) {
  const { project, index, reload } = props
  const docs = index.plan.documents
  const url = '/api/projects/' + encodeURIComponent(project) + '/documents'
  const [id, select] = useState(currentId)
  const [search, setSearch] = useState('')
  const [kind, filter] = useState('')
  const [status, setStatus] = useState('')
  const [matches, setMatches] = useState<Set<string>>()
  const [error, fail] = useState('')
  const [editor, edit] = useState<Detail | null>()
  const [refresh, refreshDetail] = useState(0)
  useEffect(() => {
    function changed() {
      select(currentId())
      window.scrollTo(0, 0)
    }
    window.addEventListener('hashchange', changed)
    return () => window.removeEventListener('hashchange', changed)
  }, [])
  const query = search.trim()
  useEffect(() => {
    fail('')
    setMatches(undefined)
    if (!query || id) return
    const controller = new AbortController()
    async function run() {
      const found = new Set<string>()
      try {
        for (let offset = 0; ; offset += 200) {
          const page = await req<{ total: number; documents: DocumentEntry[] }>(
            url + '?' + new URLSearchParams({ search: query, offset: String(offset), limit: '200' }),
            { signal: controller.signal },
          )
          for (const d of page.documents) found.add(d.document_id)
          if (offset + 200 >= page.total) break
        }
        if (!controller.signal.aborted) setMatches(found)
      } catch (e) {
        if (!controller.signal.aborted) fail(errorMessage(e))
      }
    }
    const timer = window.setTimeout(run, 220)
    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [url, id, query, docs])
  const filtered = docs.filter(
    (d) =>
      (!kind || kind === d.kind) &&
      (!status || status === d.approval_status) &&
      (!query ||
        matches?.has(d.document_id) ||
        [d.kind, ...d.item_ids, ...d.work_orders].some((k) => k.toLowerCase().includes(query.toLowerCase()))),
  )
  const groups = [...new Set([...kinds.keys(), ...docs.map((d) => d.kind)])]
  const selected = docs.find((d) => d.document_id === id)
  function saved(docId: string) {
    edit(undefined)
    reload()
    refreshDetail((n) => n + 1)
    if (id !== docId) location.hash = hashFor(docId)
    window.scrollTo(0, 0)
  }
  return (
    <section className="library">
      {id ? (
        <Reader
          key={id}
          {...props}
          id={id}
          url={url}
          edit={edit}
          refresh={refresh + '-' + selected?.revision + '-' + selected?.decision_version}
          saved={saved}
        />
      ) : (
        <>
          <div className="doc-flex">
            <h1>Document Library</h1>
            <button className="btn primary" onClick={() => edit(null)}>
              <Plus size={16} />
              New document
            </button>
          </div>
          <div className="doc-flex doc-filters">
            <label>
              <Search size={16} />
              <input
                type="search"
                aria-label="Search documents"
                placeholder="Search Markdown, titles or linked IDs"
                maxLength={300}
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </label>
            <select aria-label="Category" value={kind} onChange={(e) => filter(e.target.value)}>
              <option value="">All categories</option>
              {groups
                .filter((k) => docs.some((d) => d.kind === k))
                .map((k) => (
                  <option key={k} value={k}>
                    {kindName(k)}
                  </option>
                ))}
            </select>
            <select aria-label="Approval status" value={status} onChange={(e) => setStatus(e.target.value)}>
              <option value="">All statuses</option>
              {Object.entries(labels).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </div>
          {error ? (
            <p role="alert">{error}</p>
          ) : query && !matches ? (
            <p>Searching…</p>
          ) : (
            <>
              <p className="muted">
                {filtered.length} of {docs.length} documents
              </p>
              {groups.map((k) => {
                const rows = filtered.filter((d) => d.kind === k)
                return (
                  rows.length > 0 && (
                    <section className="doc-group" key={k}>
                      <h2>
                        {kindName(k)} <span>{rows.length}</span>
                      </h2>
                      {rows.map((d) => (
                        <a key={d.document_id} className="doc-row" href={hashFor(d.document_id)}>
                          {k === 'game-brief' ? <BookOpen size={19} /> : <FileText size={17} />}
                          <span>
                            <strong>{d.title}</strong>
                            <small>
                              Edition {d.revision} · {stamp(d.created_at)}
                              {d.producer_label && ' · ' + d.producer_label}
                              {d.item_ids.length ? ' · ' + d.item_ids.join(', ') : ''}
                              {d.work_orders.length
                                ? ' · ' + d.work_orders.length + ' WO' + (d.work_orders.length > 1 ? 's' : '')
                                : ''}
                            </small>
                          </span>
                          <Status entry={d} />
                          <ChevronRight size={15} />
                        </a>
                      ))}
                    </section>
                  )
                )
              })}
              {!filtered.length && (
                <p className="doc-empty">
                  {docs.length
                    ? 'No matching documents. Try clearing a filter.'
                    : 'Add a game brief, design specification or department guide to get started.'}
                </p>
              )}
            </>
          )}
        </>
      )}
      {editor !== undefined && (
        <Editor url={url} index={index} isDirector={props.isDirector} initial={editor} close={() => edit(undefined)} saved={saved} />
      )}
    </section>
  )
}

function Reader({
  id,
  url,
  index,
  visit,
  goRoadmap,
  isDirector,
  edit,
  refresh,
  saved,
}: Props & { id: string; url: string; edit: (d: Detail) => void; refresh: string; saved: (id: string) => void }) {
  const [revision, choose] = useState(0)
  const [doc, load] = useState<Detail>()
  const [error, fail] = useState('')
  const [raw, toggleRaw] = useState(false)
  const [deciding, decide] = useState<Detail>()
  const [retry, again] = useState(0)
  useEffect(() => {
    const c = new AbortController()
    const qs = new URLSearchParams({ document_id: id })
    if (revision) qs.set('revision', String(revision))
    fail('')
    req<Detail>(url + '/detail?' + qs, { signal: c.signal })
      .then((d) => {
        if (!c.signal.aborted) load(d)
      })
      .catch((e) => {
        if (!c.signal.aborted) fail(errorMessage(e))
      })
    return () => c.abort()
  }, [url, id, revision, refresh, retry])
  const latest = doc && doc.revision === doc.latest_revision
  return (
    <>
      <div className="doc-flex">
        <a className="btn" href="#">
          <ArrowLeft size={14} />
          All documents
        </a>
        {doc && (
          <select
            aria-label="Edition history"
            value={revision}
            onChange={(e) => {
              choose(Number(e.target.value))
              load(undefined)
            }}
          >
            {doc.history.map((h, i) => (
              <option key={h.revision} value={i ? h.revision : 0}>
                {i ? '' : 'Latest · '}Edition {h.revision} · {labels[h.approval_status]}
                {h.producer_label && ' · ' + h.producer_label}
              </option>
            ))}
          </select>
        )}
      </div>
      {error ? (
        <p role="alert">
          {error}{' '}
          <button className="btn" onClick={() => again((n) => n + 1)}>
            Retry
          </button>
        </p>
      ) : !doc ? (
        <p>Loading document…</p>
      ) : (
        <>
          <div className="doc-flex">
            <h1>{doc.title}</h1>
            <Status entry={doc} />
          </div>
          <p className="muted">
            {kindName(doc.kind)} · Edition {doc.revision} · {stamp(doc.created_at)} · {doc.author || 'Former member'}
            {doc.producer_label ? ' · Producer' : doc.via_agent ? ' via agent' : ''}
          </p>
          <p className="muted mono">
            {id}
            {doc.original_commit && (
              <span title={doc.original_commit}> · Original import {doc.original_commit.slice(0, 9)}</span>
            )}
          </p>
          <div className="doc-flex doc-actions">
            {!latest ? (
              <button
                className="btn primary"
                onClick={() => {
                  choose(0)
                  load(undefined)
                }}
              >
                Read latest edition
              </button>
            ) : (
              <>
                <button className="btn" onClick={() => edit(doc)}>
                  Edit document
                </button>
                {isDirector && (
                  <button className={doc.approval_status === 'pending_approval' ? 'btn primary' : 'btn'} onClick={() => decide(doc)}>
                    {doc.approval_status === 'accepted' ? 'Reopen edition' :
                      doc.approval_status === 'published' ? 'Record decision' : 'Review edition'}
                  </button>
                )}
              </>
            )}
            <button className="btn" onClick={() => toggleRaw(!raw)}>
              {raw ? 'Read document' : 'View Markdown'}
            </button>
          </div>
          {doc.decisions.map((d) => (
            <details key={d.version} open={d.version === doc.decision_version} className="doc-note">
              <summary>
                {labels[d.decision]} · {d.author} · {stamp(d.decided_at)}
              </summary>
              <MarkdownView text={d.evidence_md} />
            </details>
          ))}
          {(doc.item_ids.length > 0 || doc.work_orders.length > 0) && (
            <details className="doc-note">
              <summary>Linked work · {doc.item_ids.length + doc.work_orders.length}</summary>
              <div className="doc-flex doc-actions">
                {doc.item_ids.map((i) => {
                  const targets = index.items.filter((t) => t.item_id === i)
                  return targets.length ? (
                    targets.map((t) => (
                      <button className="btn" key={i + t.milestone_id} onClick={() => goRoadmap(t)}>
                        {t.kind === 'feature' ? t.milestone_id + ' · ' : ''}
                        {i} · {t.title}
                      </button>
                    ))
                  ) : (
                    <span key={i}>{i}</span>
                  )
                })}
                {doc.work_orders.map((wo) => (
                  <button className="btn" key={wo} title={index.byId.get(wo)?.title} onClick={() => visit({ wo })}>
                    {wo}
                  </button>
                ))}
              </div>
            </details>
          )}
          {raw ? <pre className="doc-body">{doc.body_md}</pre> : <Preview index={index} id={id} text={doc.body_md} />}
        </>
      )}
      {deciding && (
        <OwnerDecision
          url={url}
          doc={deciding}
          close={() => decide(undefined)}
          saved={() => {
            decide(undefined)
            saved(id)
          }}
        />
      )}
    </>
  )
}

function Preview({ index, id, text }: { index: Index; id: string; text: string }) {
  const all = useMemo(() => extractMarkdownHeadings(text), [text])
  const headings = all.filter((h) => h.level <= 2)
  const resolveLink = useMemo(() => {
    const keys = new Set(index.plan.documents.map((d) => d.document_id))
    const anchors = new Set(all.map((h) => h.id))
    return (path: string) => {
      if (path.startsWith('#')) {
        const anchor = 'md-' + path.slice(1)
        return anchors.has(anchor) ? '#' + anchor : undefined
      }
      try {
        const resolved = decodeURIComponent(new URL(path, new URL('/' + id, location.origin)).pathname.slice(1))
        if (keys.has(resolved)) return address(index.plan.project, resolved)
      } catch {
        return undefined
      }
    }
  }, [all, id, index.plan])
  return (
    <div
      onClick={(e) => {
        const link = e.target instanceof Element && e.target.closest('a[href^="#md-"]')
        if (link) {
          e.preventDefault()
          e.currentTarget.querySelector(link.getAttribute('href')!)?.scrollIntoView()
        }
      }}
    >
      {headings.length > 3 && (
        <select
          className="doc-sections"
          aria-label="Jump to section"
          value=""
          onChange={(e) => e.target.parentElement?.querySelector('.doc-body #' + e.target.value)?.scrollIntoView()}
        >
          <option value="" disabled>
            Jump to section
          </option>
          {headings.map((h) => (
            <option key={h.id} value={h.id}>
              {h.text}
            </option>
          ))}
        </select>
      )}
      <MarkdownView className="doc-body" text={text} resolveLink={resolveLink} />
    </div>
  )
}

type FormProps = { url: string; close: () => void; saved: (id: string) => void }
function useSubmission({ url, saved }: FormProps) {
  const [busy, setBusy] = useState(false)
  const [error, fail] = useState('')
  const [key, setKey] = useState(newKey)
  async function submit(id: string, fields: object) {
    setBusy(true)
    fail('')
    try {
      await req(url, { method: 'POST', body: JSON.stringify({ ...fields, idempotency_key: key }) })
      saved(id)
    } catch (e) {
      fail(errorMessage(e))
      setBusy(false)
    }
  }
  return {
    submit,
    busy,
    error,
    changed: () => {
      if (error) setKey(newKey())
    },
  }
}

function Editor({ index, initial, isDirector, ...props }: FormProps & { index: Index; initial: Detail | null; isDirector: boolean }) {
  const [id] = useState(() => initial?.document_id || 'document/' + newKey())
  const [kind, select] = useState(initial?.kind || 'design')
  const [title, rename] = useState(initial?.title || '')
  const [body, write] = useState(initial?.body_md || '')
  const [preview, show] = useState(false)
  const [refs, link] = useState([...(initial?.item_ids || []), ...(initial?.work_orders || [])])
  const [dirty, mark] = useState(false)
  const { busy, submit, error, changed } = useSubmission(props)
  const choices = new Map([
    ...index.items.map((t) => [t.item_id, t.title] as const),
    ...index.orders.filter((o) => o.stage !== 'untracked').map((o) => [o.wo, o.title] as const),
  ])
  const close = () => {
    if (!dirty || window.confirm('Discard your unsaved changes?')) props.close()
  }
  return createPortal(
    <Modal open busy={busy} title={initial ? 'Edit document' : 'New document'} onClose={close} maxWidth={900}>
      <form
        className="library doc-form"
        onChange={() => {
          mark(true)
          changed()
        }}
        onSubmit={(e) => {
          e.preventDefault()
          submit(id, {
            document_id: id,
            kind,
            title: title.trim(),
            body_md: body,
            item_ids: refs.filter((r) => !r.startsWith('WO-')),
            work_orders: refs.filter((r) => r.startsWith('WO-')),
            expected_version: initial?.revision || 0,
            expected_decision_version: initial?.decision_version || 0,
          })
        }}
      >
        <fieldset disabled={busy}>
          <div className="doc-flex">
            <label>
              Title
              <input value={title} required maxLength={300} onChange={(e) => rename(e.target.value)} />
            </label>
            <label>
              Category
              <select value={kind} disabled={!!initial} onChange={(e) => select(e.target.value)}>
                {[...new Set([...kinds.keys(), kind])].map((k) => (
                  <option value={k} key={k}>
                    {kindName(k)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          <label>
            Link to a milestone, feature or work order
            <select value="" onChange={(e) => link([...refs, e.target.value])}>
              <option disabled value="">
                Add a link…
              </option>
              {Array.from(choices)
                .filter(([r]) => !refs.includes(r))
                .map(([r, name]) => (
                  <option value={r} key={r}>
                    {r} · {name}
                  </option>
                ))}
            </select>
          </label>
          <div className="doc-flex doc-actions">
            {refs.map((r) => (
              <button
                className="btn sm"
                key={r}
                title={choices.get(r)}
                type="button"
                onClick={() => {
                  mark(true)
                  changed()
                  link(refs.filter((v) => v !== r))
                }}
              >
                {r} ×
              </button>
            ))}
          </div>
          <div className="doc-flex">
            <b>Markdown</b>
            <button type="button" className="btn" onClick={() => show(!preview)}>
              {preview ? 'Continue editing' : 'Preview'}
            </button>
          </div>
          {preview ? (
            <Preview index={index} id={id} text={body} />
          ) : (
            <textarea aria-label="Markdown" value={body} required onChange={(e) => write(e.target.value)} />
          )}
          <p className="muted">
            {isDirector
              ? 'Your edition takes effect as soon as you save. You can reopen it later.'
              : 'The new edition will appear immediately, pending the director’s approval.'}
            {' '}Previous editions keep their decisions.
          </p>
          {error && <p role="alert">{error}</p>}
          <div className="doc-flex">
            <button type="button" className="btn" onClick={close}>
              Cancel
            </button>
            <button className="btn primary" disabled={!title.trim() || !body.trim() || !dirty}>
              Save edition
            </button>
          </div>
        </fieldset>
      </form>
    </Modal>,
    document.body,
  )
}

function OwnerDecision({ doc, ...props }: FormProps & { doc: Detail }) {
  const { busy, submit, error, changed } = useSubmission({ ...props, url: props.url + '/decisions' })
  const [reason, set] = useState('')
  const accepted = doc.approval_status === 'accepted'
  const [choice, choose] = useState(accepted ? 'reopened' : 'accepted')
  return createPortal(
    <Modal open busy={busy} title={'Edition ' + doc.revision + ' · ' + doc.title} onClose={props.close}>
      <form
        className="library doc-form"
        onChange={changed}
        onSubmit={(e) => {
          e.preventDefault()
          submit(doc.document_id, {
            target: 'document',
            target_id: doc.document_id,
            revision: doc.revision,
            expected_version: doc.decision_version,
            decision: choice,
            evidence_md: reason.trim(),
          })
        }}
      >
        <fieldset disabled={busy}>
          <label>
            Decision
            <select value={choice} onChange={(e) => choose(e.target.value)}>
              {accepted ? (
                <option value="reopened">Reopen</option>
              ) : (
                <>
                  <option value="accepted">Accept</option>
                  <option value="changes_requested">Request changes</option>
                </>
              )}
            </select>
          </label>
          <label>
            Decision note
            <textarea required rows={4} value={reason} onChange={(e) => set(e.target.value)} />
          </label>
          {error && <p role="alert">{error}</p>}
          <button className="btn primary" disabled={!reason.trim()}>
            Record decision
          </button>
        </fieldset>
      </form>
    </Modal>,
    document.body,
  )
}
