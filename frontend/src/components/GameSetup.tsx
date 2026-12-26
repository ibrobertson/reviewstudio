import { useEffect, useState } from 'react'
import { Check, Copy, ExternalLink, GitBranch, Github, KeyRound, RefreshCw } from 'lucide-react'
import { producerCommand } from '../setupCommand'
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
  producers: { policy_key?: number | null; interactive: boolean; direct_override: boolean | null; own_id: number | null; connection_id: string | null; scoped: boolean; user: string; harness: string; computer: string; last_setup_at: string | null }[]
  departments: { id: string; name: string; roles: string[]; checks: string[]; guides: string[]
    can_checkout: boolean; can_decide_review: boolean }[]
  skills: Record<string, string[]>
  common_checks: string[]
  workflow: Record<string, string>
  issues: string[]
}
type Props = { producersFirst?: boolean; project: string; name: string; reload: () => Promise<unknown>; openKeys: () => void; openActivity: () => void }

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

function Registration({ data, project, url, update, openKeys, session }: {
  session?: boolean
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
  const [adding, setAdding] = useState(false)
  const [copied, setCopied] = useState(false)
  const [pending, setPending] = useState<{ command: string; expires: number; harness: string; computer: string; connection_id: string }>()
  useEffect(() => {
    if (!pending) return
    const controller = new AbortController()
    const timer = setInterval(async () => {
      if (Date.now() >= pending.expires * 1000) {
        setPending(undefined)
        setError('Setup time elapsed. Refresh to check the connection or generate a new command.')
        return
      }
      try {
        const next = await req<Overview>(url + '/overview', { signal: controller.signal })
        if (controller.signal.aborted) return
        const found = next.producers.find(p => p.own_id && p.connection_id === pending.connection_id && p.harness === pending.harness &&
          p.computer.toLowerCase() === pending.computer.toLowerCase())
        if (found?.last_setup_at) {
          update(next)
          setPending(undefined)
          setMessage('Connection verified for ' + pending.harness + ' on ' + pending.computer + '.')
        }
      } catch { /* Retry until the command expires. */ }
    }, 3000)
    return () => { clearInterval(timer); controller.abort() }
  }, [pending, url, update])

  async function connect(harness: string, computer: string, repair_id?: number) {
    if (repair_id && !window.confirm('Running this command will replace the old credential. Checkouts and default routing stay with this producer.')) return
    setBusy(true); setError(''); setMessage(''); setCopied(false)
    try {
      const ticket = await req<{token: string; expires: number; connection_id: string}>(url + '/pairings', {
        method: 'POST', body: JSON.stringify({ harness, computer, repair_id }),
      })
      const command = producerCommand(window.location.origin, project, harness, computer, ticket.token)
      setPending({ command, expires: ticket.expires, harness, computer, connection_id: ticket.connection_id })
      setAdding(false)
    } catch (e) { setError(errorMessage(e, 'Could not prepare setup')) }
    finally { setBusy(false) }
  }

  return <>
    <div className="panel">
      <header><h2>Producers</h2>
        <button className="btn primary" disabled={busy || !!pending} onClick={() => setAdding(!adding)}>
          {adding ? 'Cancel' : '+ Connect producer'}
        </button>
      </header>
      <p>Connect a producer, then tell it what to work on in its chat. It can choose ready orders and reserve them immediately.
        Connecting alone starts nothing.</p>
      {session && <p role="status">Supervised run active. Its scope and limits still apply.</p>}
      {adding && <form className="gs-form" onSubmit={e => {
        e.preventDefault()
        const fields = new FormData(e.currentTarget)
        void connect(String(fields.get('harness')), String(fields.get('computer')))
      }}>
        <div className="gs-pair">
          <label>Harness<select name="harness">{data.harnesses.map(h => <option key={h}>{h}</option>)}</select></label>
          <label>Computer<input name="computer" required maxLength={63} placeholder="Computer hostname"
            pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,62}"/></label>
        </div>
        <div><button className="btn" disabled={busy}>Generate setup command</button></div>
      </form>}
      {pending && <div>
        <strong>Finish on {pending.computer}</strong>
        <p>Run this private command from the updated kit folder on that computer. It works once and expires at {new Date(pending.expires * 1000).toLocaleTimeString()}. Keep it out of chat.</p>
        <code style={{ overflowWrap: 'anywhere' }}>{pending.command}</code>
        <div className="gs-actions">
          <button className="btn primary sm" onClick={async () => {
            const ok = await copyTextToClipboard(pending.command)
            setCopied(ok)
            if (!ok) setError('Select and copy the command manually.')
          }}><Copy size={14}/>{copied ? 'Copied' : 'Copy command'}</button>
          <button className="btn sm" onClick={() => setPending(undefined)}>Hide command</button>
          <span>Waiting for verification…</span>
        </div>
      </div>}
      {message && <p role="status">{message}</p>}
      {error && <p role="alert">{error}</p>}
      {!data.producers.length && !adding && !pending && <p>Connect a producer to give it private access to {data.name}.</p>}
      {data.producers.map((p, i) => <div key={i} className="gs-row">
        <div><strong>{p.harness} on {p.computer}</strong>
          <p>{p.user}{p.own_id && ` · Key #${p.own_id}`}{data.keys.some(k => k.default && k.id === p.own_id) && ' · Default'}</p></div>
        <span>{p.last_setup_at ? 'Verified · ' + new Date(p.last_setup_at).toLocaleString() : 'Awaiting verification'}</span>
        {p.scoped && !p.interactive && <span>{p.direct_override === false ? 'Direct requests off' : 'Automatic delivery'}</span>}
        {p.own_id && p.scoped && <div className="gs-actions">
          <button className="btn sm" disabled={busy || !!pending} onClick={() => void connect(p.harness, p.computer, p.own_id!)}>Repair</button>
          <button className="btn ghost sm" disabled={busy || !!pending} onClick={async () => {
            if (!window.confirm('Revoke access for ' + p.harness + ' on ' + p.computer + '? This stops future requests and clears its default routing.')) return
            setBusy(true); setError(''); setMessage('')
            try {
              await api.revokeApiKey(p.own_id!)
              update(await req<Overview>(url + '/overview'))
            } catch (e) { setError(errorMessage(e, 'Could not revoke access')) }
            finally { setBusy(false) }
          }}>Revoke</button>
        </div>}
        {p.own_id && !p.scoped && <span>Shared key · Manage in Advanced</span>}
      </div>)}
      <p>Verification shows the last successful setup check. A producer may be offline now.</p>
    </div>
    <details className="panel"><summary>Advanced · Producer settings and API keys</summary>
      {data.permissions.accept && data.producers.some(p => p.policy_key) && <>
        <header><h2>Direct requests</h2></header>
        <p>By default, producers take requests in chat unless you choose Automatic delivery.
          Allowing direct requests on an automatic listener changes it to notifications only.
          Turning them off leaves the saved delivery mode in effect. Stop a running producer in its chat.</p>
        {data.producers.filter(p => p.policy_key).map(p => <label key={p.policy_key} className="gs-row">
          {p.user} · {p.harness} on {p.computer}
          <select disabled={busy || !!pending} aria-label={`Direct requests for ${p.user}, ${p.harness} on ${p.computer}`}
            value={p.direct_override == null ? 'default' : p.direct_override ? 'allow' : 'off'}
            onChange={async event => {
              const choice = event.currentTarget.value
              const enabled = choice === 'default' ? null : choice === 'allow'
              setBusy(true); setError(''); setMessage('')
              try {
                update(await req<Overview>(url + '/producers/' + p.policy_key + '/interactive', {
                  method: 'PUT', body: JSON.stringify({ enabled, harness: p.harness, computer: p.computer }),
                }))
                setMessage('Producer settings saved. Existing checkouts are unchanged.')
              } catch (e) { setError(errorMessage(e, 'Could not save producer settings')) }
              finally { setBusy(false) }
            }}>
            <option value="default">Default · Follow delivery mode</option>
            <option value="allow">Always allow direct requests</option>
            <option value="off">Turn off direct requests</option>
          </select>
        </label>)}
      </>}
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
              placeholder="Studio-01" pattern="[A-Za-z0-9][A-Za-z0-9._\-]{0,62}"
              title="Start with a letter or number. Use letters, numbers, dots, underscores or hyphens."/></label>
          </div>
          <div className="gs-actions">
            <button className="btn primary" disabled={busy}>{selected.harness ? 'Save changes' : 'Register producer'}</button>
            {selected.harness && <button type="button" className="btn" disabled={busy} onClick={() => void save()}>Remove registration</button>}

          </div>
        </form>
        {selected.harness && <div><p>Ask this producer to check its MCP connection, then refresh this page.</p>
          <code>Call get_game_setup with project "{project}" and expected_key_id {selected.id}. Confirm the profile matches {selected.harness} on {selected.computer}.</code></div>}
      </> : <p>Create a key for this game to register a producer.</p>}
    </details>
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

export function GameSetup({ producersFirst, project, name, reload, openKeys, openActivity }: Props) {
  const url = '/api/projects/' + encodeURIComponent(project)
  const [data, setData] = useState<Overview>()
  const [summary, setSummary] = useState<{ feedback: unknown[]; session_active: boolean }>()
  const [section, show] = useState<typeof sections[number]>(producersFirst ? 'Producers' : 'General')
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
    {data && section === 'Producers' && <Registration session={summary?.session_active} project={project} url={url + '/game-setup'} data={data} update={setData} openKeys={openKeys}/>}
    {data && section === 'Departments' && <Departments data={data}/>}
    {data && section === 'Workflow' && <div className="panel"><h2>Workflow rules</h2>
      <p>{data.permissions.create_work_order ? 'You can create work orders.' : 'A project lead can create work orders for you.'}
        {data.permissions.accept && ' You have final acceptance as game owner.'}</p>
      {Object.entries(data.workflow).map(([step, rule]) => <div key={step} className="gs-rule"><strong>{step}</strong><p>{rule}</p></div>)}
    </div>}
  </section>
}
