import { useEffect, useState } from 'react'
import { Check, Copy, ExternalLink, GitBranch, Github, KeyRound, RefreshCw } from 'lucide-react'
import { req } from '../api'
import { copyTextToClipboard, errorMessage } from '../utils'

type Setup = { repository: string; public_key: string; main_head: string; checked_at: string }

export function GameSetup({ project, name }: { project: string; name: string }) {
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
        setRepo(data.repository)
        setNotice(changed ? 'Repository verified and saved.' : 'GitHub connection verified.')
      }
    } catch (e) { setError(errorMessage(e, 'Could not verify GitHub')) }
    finally { setBusy(false) }
  }
  return <section className="game-setup">
    <div className="page-title"><div><div className="eyebrow">{name}</div><h1>Game Setup</h1></div></div>
    <div className="panel">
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
  </section>
}
