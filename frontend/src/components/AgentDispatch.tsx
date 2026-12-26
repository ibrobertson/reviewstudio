import { useEffect, useState } from 'react'
import { req } from '../api'

type Delivery = {
  id: number
  claim_id: number | null
  review_id: string | null
  feedback_id: number
  state: string
  attempts: number
  updated: number
  error_summary?: string
  error_detail?: string
}

type Status = {
  mode: string
  effective_mode?: string
  seen: number
  quota_until?: number
  online: boolean
  client: string
  kit_commit?: string
  server_kit_commit?: string
  update_available?: boolean
  kit_update_supported?: boolean
  kit_auto_update?: boolean
  kit_update_pending?: boolean
  kit_update_result?: KitUpdateResult | null
  deliveries: Delivery[]
}

type KitUpdateResult = {
  ok: boolean
  from_commit: string
  to_commit: string
  updated: string[]
  skipped: string[]
  backed_up: string[]
  install_ok: boolean
  error: string
  at: number
}

function KitResult({r}: {r: KitUpdateResult}) {
  const when = new Date(r.at*1000).toLocaleString()
  return <details className="kit-update-result">
    <summary>
      {r.ok ? `Last kit update ${when}: ${r.from_commit.slice(0,7) || 'unknown'} → ${r.to_commit.slice(0,7)}, ${r.updated.length} file(s) updated` : `Last kit update failed ${when}`}
      {r.skipped.length ? `, ${r.skipped.length} skipped because they were edited on that machine` : ''}
      {r.error ? ` — ${r.error}` : ''}
    </summary>
    {r.updated.length > 0 && <><strong>Updated</strong><ul>{r.updated.map(f=><li key={f}><code>{f}</code></li>)}</ul></>}
    {r.skipped.length > 0 && <><strong>Skipped (edited on that machine; run update_kit.py --force there to replace them, keeping a .bak)</strong><ul>{r.skipped.map(f=><li key={f}><code>{f}</code></li>)}</ul></>}
    {r.backed_up.length > 0 && <><strong>Replaced, with a .bak copy kept</strong><ul>{r.backed_up.map(f=><li key={f}><code>{f}</code></li>)}</ul></>}
  </details>
}

export function AgentDispatch({game, keyId, origin}: {game:string; keyId:number; origin:string}) {
  const endpoint = `/api/projects/${encodeURIComponent(game)}/dispatch/${keyId}`
  const [data, setData] = useState<Status>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [client, setClient] = useState('notify')
  const [syncRemote, setSyncRemote] = useState(false)
  const [remoteName, setRemoteName] = useState('origin')
  const [checked, setChecked] = useState('')
  const [copied, setCopied] = useState(false)
  const [copiedUpdate, setCopiedUpdate] = useState(false)
  useEffect(() => {
    if (busy) return
    let live = true
    const refresh = () => req<Status>(endpoint).then(r => {
      if (live) setData(r)
    }).catch(() => { if (live) setData(undefined) })
    refresh()
    const timer = setInterval(refresh, 8000)
    return () => { live = false; clearInterval(timer) }
  }, [endpoint, busy])

  async function change(action:string, delivery_id?:number) {
    if (action === 'automatic' && !window.confirm('Allow your local listener to edit reserved files, commit changes and submit review rounds for pending and new checkouts?')) return
    setBusy(true)
    setError('')
    try {
      setData(await req<Status>(endpoint, {method:'PUT', body:JSON.stringify({action,delivery_id})}))
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not update dispatch.')
    } finally { setBusy(false) }
  }
  const safeRemote = remoteName.replace(/[^A-Za-z0-9._/-]/g, '').replace(/^-+/, '') || 'origin'
  const remoteFlag = client !== 'notify' && syncRemote ? ` --remote ${safeRemote}` : ''
  const command = `python3 ~/reviewstudio/kit/tools/review_listener.py --project ${game} --key-id ${keyId} --client ${client}` +
    (client === 'notify' ? '' : ' --repo "$REVIEW_STUDIO_REPO"') + remoteFlag + (client === 'custom' ? ' -- /path/to/agent' : '')
  const updateCommand = `python3 <your kit folder>/tools/update_kit.py --url ${origin}`
  const prompt = `Help me set up a persistent ReviewStudio listener for ${game}, key #${keyId}. Use my paired producer at ${origin}. For notify or custom clients select its harness with REVIEW_STUDIO_HARNESS` +
    (client !== 'notify' && syncRemote ? `, plus REVIEW_STUDIO_REMOTE=${safeRemote} for multi-machine Git branch sync` : '') +
    `. Never print the key. Check the starter kit's TEAM.md and verify the game, key and machine with get_game_setup and get_producer_brief. Ask before installing a background service or enabling edits. Run this command from my machine with the correct local paths and keep the listener running. ${command}`
  return <>
    <h2>4 · Review delivery</h2>
    <p><strong>{!data ? 'Checking connection…' : data.online ? data.deliveries.some(d=>d.state==='working') ? 'Busy' : 'Online' : 'Offline'}</strong>
      {data?.seen ? ` · ${data.client} · Last check ${new Date(data.seen*1000).toLocaleString()}` : ' · Waiting for a listener'}
      {data?.kit_commit ? <> · <code title="Listener kit commit">kit {data.kit_commit.slice(0, 7)}</code></> : null}</p>
    {data?.update_available && (
      <div className="team-alert" role="status">
        <div>
          <strong>Kit update available</strong> — listener is on <code>{data.kit_commit?.slice(0, 7)}</code>, server is on <code>{data.server_kit_commit?.slice(0, 7)}</code>.{' '}
          {data.kit_update_supported
            ? (data.kit_update_pending
                ? 'Updating: the listener picks this up within about 15 seconds, updates the files you haven\'t edited, relinks skills and restarts itself.'
                : 'Update kit downloads the new kit on the listener machine, keeps any files you edited there, relinks skills and restarts the listener.')
            : 'This listener is too old to update itself. Run this once on the listener machine (in ~/claude-gamedev-kit or ~/reviewstudio/kit), then restart it; later updates are one click:'}
        </div>
        <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginTop: 8 }}>
          {data.kit_update_supported && (
            <button type="button" className="btn sm primary" disabled={busy || !!data.kit_update_pending} onClick={() => change('kit_update')}>
              {data.kit_update_pending ? 'Updating…' : 'Update kit'}
            </button>
          )}
          <code className="agent-prompt" style={{ padding: '6px 10px' }}>{updateCommand}</code>
          <button type="button" className="btn sm" onClick={async () => {
            try { await navigator.clipboard.writeText(updateCommand); setCopiedUpdate(true); window.setTimeout(() => setCopiedUpdate(false), 2000) }
            catch { setError('Clipboard unavailable. Copy the update command above.') }
          }}>{copiedUpdate ? 'Copied' : 'Copy update command'}</button>
        </div>
      </div>
    )}
    {data?.kit_update_supported && (
      <label style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
        <input type="checkbox" disabled={busy} checked={!!data.kit_auto_update}
          onChange={e => {
            if (e.target.checked && !window.confirm('Install new kit versions on this listener machine as soon as this server has them, without asking? Files you edited there are still kept.')) return
            change(e.target.checked ? 'kit_auto_on' : 'kit_auto_off')
          }} />
        Update this listener's kit automatically
      </label>
    )}
    {data?.kit_update_result && <KitResult r={data.kit_update_result} />}
    <div className="agent-selectors">
      <label>Delivery mode
        <select disabled={busy || !data} value={data?.mode || 'manual'} onChange={e=>change(e.target.value)}>
          <option value="manual">Manual</option>
          <option value="notify">Notify only</option>
          <option value="automatic">Automatic execution</option>
        </select>
      </label>
      <label>Listener setup for
        <select value={client} onChange={e=>{setClient(e.target.value); setCopied(false)}}>
          <option value="notify">Terminal notifications</option>
          <option value="codex">Codex CLI</option>
          <option value="claude">Claude Code</option>
          <option value="agy">Agy CLI</option>
          <option value="opencode">OpenCode</option>
          <option value="custom">Other CLI with stdin</option>
        </select>
      </label>
      {client !== 'notify' && (
        <label style={{ alignSelf: 'end' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
            <input
              type="checkbox"
              checked={syncRemote}
              onChange={e => { setSyncRemote(e.target.checked); setCopied(false) }}
            />
            Sync work branches via Git remote (multi-machine)
          </span>
          {syncRemote && (
            <input
              aria-label="Git remote name"
              value={remoteName}
              onChange={e => { setRemoteName(e.target.value); setCopied(false) }}
              placeholder="origin"
              style={{ padding: '6px 8px', width: 140 }}
            />
          )}
        </label>
      )}
    </div>
    <p>Run one listener per key and game on your machine. Manual pauses delivery. Notify only prints assignments in the listener terminal. Automatic execution needs an execution client and reserved paths. Open a review to reserve paths during checkout. Changing your default leaves other listeners configured.{client !== 'notify' && syncRemote ? ` With --remote ${safeRemote}, the listener fetches before editing and pushes your work branch before submitting (never merges or pushes main).` : ''}</p>
    {client === 'agy' && <p>Install and sign in to the Agy CLI on the listener machine. Use the updated kit and an agy version with stream-json support.</p>}
    {client === 'opencode' && <p>Use the updated kit and a configured OpenCode model. Each delivery runs in a separate, archived session.</p>}
    <code className="agent-prompt">{command}</code>
    <div style={{display:'flex',gap:8,flexWrap:'wrap'}}>
      <button className="btn sm" onClick={async()=>{try {await navigator.clipboard.writeText(prompt);setCopied(true)} catch {setError('Clipboard unavailable. Copy the command above.')}}}>{copied?'Copied':'Copy listener prompt'}</button>
      <button className="btn sm" disabled={busy} onClick={async()=>{
        try {
          const r = await req<Status>(endpoint)
          setData(r)
          setChecked(r.online ? 'Listener contacted the server within two minutes.' : 'No recent contact. Start the listener on your machine.')
        } catch { setChecked('Unable to reach the dispatch service.') }
      }}>Test connection</button>
      <button className="btn sm" disabled={busy || !data} onClick={()=>change('test')}>Send test review</button>
      <a href={origin+'/kit.tar.gz'} className="btn sm">Download kit</a>
    </div>
    {checked && <p role="status">{checked}</p>}
    {!!data?.quota_until && <p role="status">This producer reached its quota. Automatic work is paused until {new Date(data.quota_until * 1000).toLocaleString()}. Your delivery mode stays unchanged.</p>}
    {data?.mode==='automatic' && data.effective_mode==='notify' && <p role="status">Notifications only while the owner prioritizes direct requests or a paired supervisor handles this producer. Automatic delivery resumes when both are off.</p>}
    {data?.mode==='automatic' && data.effective_mode!=='notify' && data.online && data.client==='notify' && <p role="alert">This listener can only notify. Restart it with an execution client to pick up queued work.</p>}
    <p className="muted">A test never edits files. Look for “notified” within 30 seconds. Check the worktree before retrying a failed run.</p>
    {error && <p role="alert">{error}</p>}
    {data?.deliveries.map(d=><div key={d.id} className="delivery-row">
      <div style={{display:'flex',gap:10,alignItems:'center',flexWrap:'wrap',overflowWrap:'anywhere'}}>
        <strong>{d.state}</strong>
        <span>{d.claim_id ? `#${d.claim_id} · ${d.feedback_id?'Feedback':'Review'} · ${d.review_id}` : 'Connection test'}</span>
        <small className="muted">{new Date(d.updated*1000).toLocaleString()} · {d.attempts} attempts</small>
        {(d.state==='failed'||(d.state==='notified' && d.claim_id && (data.effective_mode ?? data.mode)==='automatic')) &&
          <button className="btn sm" disabled={busy} onClick={()=>change('retry',d.id)}>Retry</button>}
      </div>
      {(d.error_summary || d.error_detail) && (
        <div className="delivery-error">
          {d.error_summary && <div>{d.error_summary}</div>}
          {d.error_detail && d.error_detail !== d.error_summary && (
            <details>
              <summary>Listener error log</summary>
              <pre>{d.error_detail}</pre>
            </details>
          )}
        </div>
      )}
    </div>)}
  </>
}
