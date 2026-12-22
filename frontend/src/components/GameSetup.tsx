import { useEffect, useState } from 'react'
import { Check, Copy, ExternalLink, GitBranch, Github, KeyRound, RefreshCw } from 'lucide-react'
import { api, req } from '../api'
import { copyTextToClipboard, errorMessage } from '../utils'

type Setup = { repository: string; public_key: string; main_head: string; checked_at: string }

function Repository({ project, connected }: { project: string; connected: () => void }) {
  const url = '/api/projects/' + encodeURIComponent(project) + '/game-setup'
  const [saved, setSaved] = useState<Setup | null>(null)
  const [repo, setRepo] = useState('')
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  useEffect(() => {
    let active = true
    req<Setup>(url).then(data => {
      if (active) { setSaved(data); setRepo(data.repository) }
    }).catch(e => { if (active) setError(errorMessage(e, 'Could not load game settings')) })
    return () => { active = false }
  }, [url])

  const repository = repo.trim()
  const valid = /^[a-zA-Z0-9][a-zA-Z0-9-]{0,38}\/[a-zA-Z0-9_.-]{1,100}$/.test(repository)
    && !['.', '..'].includes(repository.split('/')[1])
  const changed = saved?.repository !== repository
  async function update(create: boolean) {
    setBusy(true); setError(''); setNotice('')
    try {
      const data = create ? await req<Setup>(url + '/key', { method: 'POST' })
        : await req<Setup>(url, { method: 'PUT', body: JSON.stringify({ repository }) })
      setSaved(data)
      if (!create) {
        connected()
        setRepo(data.repository)
        setNotice(changed ? 'Repository verified and saved.' : 'GitHub connection verified.')
      }
    } catch (e) { setError(errorMessage(e, 'Could not verify GitHub')) }
    finally { setBusy(false) }
  }
  return <div className="panel">
      <header><Github size={20}/><h2>GitHub</h2>
        {saved?.main_head && <span className="pill green"><Check size={13}/> Verified {new Date(saved.checked_at).toLocaleString()}</span>}
      </header>
      <p>ReviewStudio checks that the approved commit is on GitHub’s <strong>main</strong> branch before marking a checkout merged. If the check fails, the order stays in Merge Queue.</p>
      {saved && <>
        {saved.main_head && <div className="gs-head">
          <GitBranch size={15}/><a href={'https://github.com/' + saved.repository + '/tree/main'} target="_blank" rel="noreferrer">{saved.repository}</a>
          <span>main</span>
          <a className="mono" href={'https://github.com/' + saved.repository + '/commit/' + saved.main_head} target="_blank" rel="noreferrer">{saved.main_head.slice(0, 10)}</a>
        </div>}
        <label>Repository
          <input value={repo} disabled={busy} placeholder="owner/repository" autoComplete="off" spellCheck={false}
            onChange={ev => { setRepo(ev.target.value); setNotice(''); setError('') }}/>
        </label>
        {!saved.public_key ? <div><button className="btn" disabled={busy} onClick={() => update(true)}><KeyRound size={15}/>Create deploy key</button></div> :
          <details open={!saved.repository || changed}>
            <summary>Read-only deploy key</summary>
            <p>Add this public key to the repository’s deploy keys. Leave “Allow write access” unchecked.</p>
            <code>{saved.public_key}</code>
            <div className="gs-actions">
              <button className="btn sm" onClick={async () => {
                const ok = await copyTextToClipboard(saved.public_key)
                setCopied(ok)
                if (!ok) setError('Select the public key above and copy it manually.')
              }}><Copy size={14}/>{copied ? 'Copied' : 'Copy public key'}</button>
              {valid && <a href={'https://github.com/' + repository + '/settings/keys/new'} target="_blank" rel="noreferrer">Add key on GitHub <ExternalLink size={12}/></a>}
            </div>
          </details>}
        {saved.public_key && <div className="gs-actions">
          <button className="btn primary" disabled={busy || !valid} onClick={() => update(false)}>
            <RefreshCw size={14}/>{busy ? 'Checking…' : changed ? 'Verify and save' : 'Check connection'}
          </button>
          {changed && saved.repository && <button className="btn" disabled={busy} onClick={() => { setRepo(saved.repository); setError('') }}>Cancel</button>}
          <span role="status">{notice}</span>
        </div>}
      </>}
      {!saved && !error && <p>Loading settings…</p>}
      {error && <p role="alert">{error}</p>}
    </div>
}

type AgentKey = { id: number; name: string; default: boolean; harness: string | null; computer: string | null }
type Overview = {
  owner: string
  name: string
  description: string
  status_owner: string
  permissions: { accept: boolean; create_work_order: boolean }
  github: { repository: string | null; checked_at: string | null }
  harnesses: string[]
  keys: AgentKey[]
  producers: { user: string; harness: string; computer: string; last_setup_at: string | null }[]
  departments: { id: string; name: string; roles: string[]; checks: string[]; guides: string[]
    can_checkout: boolean; can_decide_review: boolean }[]
  skills: Record<string, string[]>
  common_checks: string[]
  workflow: Record<string, string>
  issues: string[]
}
type Props = { project: string; name: string; reload: () => Promise<unknown>; openKeys: () => void; openActivity: () => void }

function Identity({ project, data, refresh }: { project: string; data: Overview; refresh: () => void }) {
  const [edit, setEdit] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  return <div className="panel">
    <header><h2>{data.name}</h2>{data.permissions.accept && !edit &&
      <button className="btn sm" onClick={() => setEdit(true)}>Edit details</button>}</header>
    <div className="gs-head"><span>Owner · {data.owner}</span><span className="mono">{project}</span>
      <span>Work order status · {data.status_owner === 'reviewstudio' ? 'ReviewStudio' : data.status_owner}</span></div>
    {edit ? <form className="gs-form" onSubmit={async e => {
      e.preventDefault()
      const fields = new FormData(e.currentTarget)
      const name = String(fields.get('name')).trim()
      if (!name) { setError('Enter a game name.'); return }
      setBusy(true); setError('')
      try {
        await api.patchProject(project, { name, description: String(fields.get('description')).trim() })
        setEdit(false); refresh()
      } catch (e) { setError(errorMessage(e, 'Could not update the game')) }
      finally { setBusy(false) }
    }}>
      <label>Game name<input required name="name" defaultValue={data.name}/></label>
      <label>Description<textarea rows={3} name="description" defaultValue={data.description}/></label>
      <div className="gs-actions"><button className="btn primary" disabled={busy}>Save details</button>
        <button type="button" className="btn" disabled={busy} onClick={() => { setEdit(false); setError('') }}>Cancel</button></div>
      {error && <p role="alert">{error}</p>}
    </form> : data.description && <p>{data.description}</p>}
  </div>
}

function Registration({ data, project, url, update, openKeys }: {
  data: Overview; project: string; url: string; update: (data: Overview) => void; openKeys: () => void
}) {
  const [keyId, setKeyId] = useState<number>()
  const selected = data.keys.find(k => k.id === keyId) ?? data.keys.find(k => k.default) ?? data.keys[0]
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  async function save(fields?: FormData) {
    setBusy(true); setError(''); setMessage('')
    try {
      const changed = await req<Overview>(url + '/producers/' + selected.id, fields
        ? { method: 'PUT', body: JSON.stringify({ harness: fields.get('harness'), computer: fields.get('computer') }) }
        : { method: 'DELETE' })
      update(changed)
      setMessage(fields ? 'Registration saved.' : 'Registration removed. The key still works.')
    } catch (e) { setError(errorMessage(e, 'Could not update this producer')) }
    finally { setBusy(false) }
  }
  return <>
    <div className="panel">
      <header><h2>Your producer</h2><button className="btn sm" onClick={openKeys}>Manage keys &amp; default</button></header>
      <p>Use a separate key for each harness and computer. Registration labels new checkouts and transfers for this game. Your default agent controls who receives new work.</p>
      {selected ? <>
        <label>Agent key<select value={selected.id} disabled={busy} onChange={e => {
          setKeyId(Number(e.target.value)); setError(''); setMessage('')
        }}>{data.keys.map(k => <option value={k.id} key={k.id}>{k.name} (#{k.id}){k.default ? ' · Default' : ''}</option>)}</select></label>
        <form className="gs-form" key={[selected.id, selected.harness, selected.computer].join('/')}
          onSubmit={e => { e.preventDefault(); void save(new FormData(e.currentTarget)) }}>
          <div className="gs-pair">
            <label>Harness<select required name="harness" defaultValue={selected.harness ?? ''}>
              <option disabled value="">Choose a harness</option>
              {data.harnesses.map(h => <option key={h}>{h}</option>)}
            </select></label>
            <label>Computer<input name="computer" required maxLength={63} defaultValue={selected.computer ?? ''}
              placeholder="Guenhyvar" pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,62}"
              title="Start with a letter or number. Use letters, numbers, dots, underscores or hyphens."/></label>
          </div>
          <div className="gs-actions">
            <button className="btn primary" disabled={busy}>{selected.harness ? 'Save changes' : 'Register producer'}</button>
            {selected.harness && <button type="button" className="btn" disabled={busy} onClick={() => void save()}>Remove registration</button>}
            {message && <span role="status">{message}</span>}
          </div>
          {error && <p role="alert">{error}</p>}
        </form>
        {selected.harness && <div><p>Ask this producer to check its MCP connection, then refresh this page.</p>
          <code>Call get_game_setup with project "{project}" and expected_key_id {selected.id}. Confirm the profile matches {selected.harness} on {selected.computer}.</code></div>}
      </> : <p>Create a key for this game to register a producer.</p>}
    </div>
    <div className="panel">
      <h2>{data.permissions.accept ? 'Registered producers' : 'Your registrations'}</h2>
      <p>Last setup fetch shows when the key retrieved game settings through MCP. It doesn’t tell you whether the producer is still running.</p>
      {!data.producers.length && <p>No registered producers yet.</p>}
      {data.producers.map((p, i) => <div key={i} className="gs-row">
        <div><strong>{p.harness} on {p.computer}</strong><p>{p.user}</p></div>
        <span>{p.last_setup_at ? 'Last setup fetch · ' + new Date(p.last_setup_at).toLocaleString() : 'No setup fetch yet'}</span>
      </div>)}
    </div>
  </>
}

function Departments({ data }: { data: Overview }) {
  return <div className="panel">
    <header><h2>Departments</h2><span className="mono">/kit</span></header>
    <p>Expand a department to see the skills, checks and guides that producers receive. Your access is shown for each department.</p>
    <div>{data.departments.map(d => <details key={d.id} className="gs-dept">
      <summary><span>{d.name}</span><span>{d.roles.join(' · ') || 'No assigned role'}</span></summary>
      <p>{d.can_checkout ? 'You can check out work.' : 'No checkout access.'} {d.can_decide_review && 'You can decide reviews.'}</p>
      {d.roles.map(r => <p key={r}><strong>{r}</strong> · {data.skills[r].join(', ') || 'Built-in instructions'}</p>)}
      {d.checks.map(c => <p key={c}>{c}</p>)}
      {!!d.guides.length && <p className="mono">{d.guides.join(' · ')}</p>}
    </details>)}</div>
    <h3>Shared checks</h3>
    {data.common_checks.map(c => <p key={c}>{c}</p>)}
    <p>The review-editor checks evidence and review copy across departments.</p>
  </div>
}

const sections = ['General', 'Producers', 'Departments', 'Workflow'] as const

export function GameSetup({ project, name, reload, openKeys, openActivity }: Props) {
  const url = '/api/projects/' + encodeURIComponent(project)
  const [data, setData] = useState<Overview>()
  const [summary, setSummary] = useState<{ feedback: unknown[]; session_active: boolean }>()
  const [section, show] = useState<typeof sections[number]>('General')
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)
  const refresh = () => setVersion(v => v + 1)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    setError('')
    setSummary(undefined)
    req<Overview>(url + '/game-setup/overview', { signal })
      .then(d => { if (!signal.aborted) setData(d) })
      .catch(e => { if (!signal.aborted) { setData(undefined); setError(errorMessage(e, 'Could not load Game Setup')) } })
    req<{ feedback: unknown[]; session_active: boolean }>(url + '/roadmap/summary', { signal })
      .then(s => { if (!signal.aborted) setSummary(s) })
      .catch(() => { if (!signal.aborted) setSummary(undefined) })
    return () => controller.abort()
  }, [url, version])
  const fetched = data?.producers.filter(p => p.last_setup_at).length ?? 0
  return <section className="game-setup">
    <div className="page-title"><div><div className="eyebrow">{name}</div><h1>Game Setup</h1></div>
      <button className="btn sm" onClick={refresh}><RefreshCw size={14}/> Refresh</button></div>
    <div className="gs-nav">{sections.map(s => <button key={s} aria-pressed={s === section} onClick={() => show(s)}>{s}</button>)}</div>
    {error && <p role="alert">{error}</p>}
    {!error && !data && <p>Loading game settings…</p>}
    {data && section === 'General' && <>
      <Identity project={project} data={data} refresh={() => { refresh(); void reload() }}/>
      <div className="panel">
        <h2>Diagnostics</h2>
        <div className="gs-metrics">
          <button onClick={() => show('Producers')}><strong>{data.producers.length ? fetched + ' of ' + data.producers.length : 'Set up'}</strong>MCP setup checks</button>
          <button onClick={openActivity}><strong>{summary?.feedback.length ?? '—'}</strong>Unresolved feedback</button>
          <div><strong>{summary ? summary.session_active ? 'Authorized' : 'Paused' : '—'}</strong>Producer session</div>
        </div>
        {!!data.producers.length && <p>The MCP count includes registered producers that have fetched setup at least once.</p>}
        {!data.producers.length && <p>Register a producer to see when it last retrieved the game settings.</p>}
        {data.issues.map(msg => <p className="gs-warning" key={msg}>{msg}</p>)}
      </div>
      {data.permissions.accept ? <Repository key={data.github.checked_at} project={project} connected={refresh}/> :
        <div className="panel"><h2>GitHub</h2><p>{data.github.repository ? data.github.repository + ' · main' : 'Awaiting owner setup'}</p></div>}
    </>}
    {data && section === 'Producers' && <Registration project={project} url={url + '/game-setup'} data={data} update={setData} openKeys={openKeys}/>}
    {data && section === 'Departments' && <Departments data={data}/>}
    {data && section === 'Workflow' && <div className="panel"><h2>Workflow rules</h2>
      <p>{data.permissions.create_work_order ? 'You can create work orders.' : 'A project lead can create work orders for you.'}
        {data.permissions.accept && ' You have final acceptance as game owner.'}</p>
      {Object.entries(data.workflow).map(([step, rule]) => <div key={step} className="gs-rule"><strong>{step}</strong><p>{rule}</p></div>)}
    </div>}
  </section>
}
