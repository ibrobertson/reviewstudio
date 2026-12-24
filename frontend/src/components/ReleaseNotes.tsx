import { useEffect, useState } from 'react'
import { Copy, ExternalLink, Link2 } from 'lucide-react'
import { req, studioDate } from '../api'
import { copyTextToClipboard, errorMessage } from '../utils'

type Entry = {id: string; title: string; approved_at: string; thumb_id: number | null}
type Published = {token: string; title: string; created_at: string; expires_at: string}
type Notes = {game: string; items: Entry[]; links: Published[]; more: boolean}
const linkPath = (token: string) => '/release-notes/' + encodeURIComponent(token)

export function ReleaseNotes({ project }: { project: string }) {
  const endpoint = '/api/projects/' + encodeURIComponent(project) + '/release-notes'
  const [start, setStart] = useState('')
  const [end, setEnd] = useState('')
  const [preview, setPreview] = useState<Notes>()
  const [excluded, setExcluded] = useState<string[]>([])
  const [images, setImages] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [reload, setReload] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    setError('')
    setNotice('')
    setPreview(undefined)
    setExcluded([])
    setImages(false)
    const qs = new URLSearchParams()
    if (start) qs.set('start', start)
    if (end) qs.set('end', end)
    req<Notes>(endpoint + '?' + qs, { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setPreview(result) })
      .catch(e => { if (!controller.signal.aborted) setError(errorMessage(e)) })
    return () => controller.abort()
  }, [endpoint, start, end, reload])

  const selected = preview?.items.filter(item => !excluded.includes(item.id)) || []
  const copy = async (value: string, message: string) => {
    setNotice(await copyTextToClipboard(value) ? message : 'Could not access the clipboard.')
  }
  const copyText = () => copy([preview?.game + ' · Release notes', '',
    ...selected.map(item => '• ' + item.title + ' (' + item.approved_at.slice(0,10) + ')')].join('\n'), 'Notes copied')
  const share = async () => {
    if (!preview || busy || !selected.length) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const items = selected.map(item => ({ ...item, thumb_id: images ? item.thumb_id : null }))
      const link = await req<Published>(endpoint, {method:'POST', body:JSON.stringify({ items })})
      setPreview({ ...preview, links:[link, ...preview.links] })
      setNotice('Link created. Use Copy link to share it.')
    } catch (e) { setError(errorMessage(e)) }
    finally { setBusy(false) }
  }
  const revoke = async (token: string) => {
    if (!preview || busy) return
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await req(endpoint + '/' + encodeURIComponent(token), {method:'DELETE'})
      setPreview({ ...preview, links:preview.links.filter(link => link.token !== token) })
      setNotice('Link revoked')
    } catch (e) { setError(errorMessage(e)) }
    finally { setBusy(false) }
  }

  return <section className="personal-page">
    <div className="page-title">
      <div>
        <div className="eyebrow">Game owner</div>
        <h1>Release notes</h1>
        <p className="subtitle">Choose approved reviews to include in an update for {preview?.game || project}.</p>
      </div>
    </div>
    <div className="notes-controls">
      <label>Approved from <input type="date" disabled={busy} value={start} onChange={e => setStart(e.target.value)} /></label>
      <label>Through <input type="date" disabled={busy} value={end} onChange={e => setEnd(e.target.value)} /></label>
      <span className="muted">Dates in UTC</span>
      <button className="btn sm" disabled={busy} onClick={() => { setStart(''); setEnd(''); setReload(n=>n+1) }}>Reset</button>
    </div>
    {error && <p role="alert">{error} <button className="btn sm" onClick={() => setReload(n=>n+1)}>Refresh preview</button></p>}
    {notice && <p role="status" className="notes-notice">{notice}</p>}
    {preview ? <>
      <div className="notes-layout">
        <div className="panel notes-list">
          <div className="notes-heading">
            <strong>Approved reviews · {selected.length} selected</strong>
            {!!preview.items.length && <button className="btn ghost sm" disabled={busy}
              onClick={() => setExcluded(selected.length ? preview.items.map(r=>r.id) : [])}>
              {selected.length ? 'Clear selection' : 'Select all'}</button>}
          </div>
          {preview.more && <p>Showing the latest 100 approvals. Narrow the dates to find older reviews.</p>}
          {!preview.items.length && <p>No approved reviews in this date range.</p>}
          {preview.items.map(item => <label key={item.id} className="release-entry">
            <input type="checkbox" disabled={busy} checked={!excluded.includes(item.id)}
              onChange={e=>setExcluded(e.target.checked ? excluded.filter(id=>id!==item.id) : [...excluded,item.id])}/>
            {images && item.thumb_id && <img src={'/api/media/'+item.thumb_id+'/thumb'} alt="" loading="lazy"/>}
            <span><strong>{item.title}</strong><time dateTime={item.approved_at}>{item.approved_at.slice(0,10)}</time></span>
          </label>)}
        </div>
        <aside className="panel notes-share">
          <h2>Share an update</h2>
          <p>Anyone with a link can see the game name, selected titles, approval dates and optional thumbnails for 30 days. Private comments stay out.</p>
          <label><input type="checkbox" checked={images} disabled={busy}
            onChange={e=>setImages(e.target.checked)}/> Include thumbnails in the link</label>
          <button className="btn primary" onClick={share} disabled={busy || !selected.length}><Link2 size={15}/> Create viewer link</button>
          <button className="btn" onClick={copyText} disabled={busy || !selected.length}><Copy size={14}/> Copy as text</button>
          {!!preview.links.length && <h3>Active links</h3>}
          {preview.links.map(link => <div className="notes-link" key={link.token}>
            <a href={linkPath(link.token)} target="_blank" rel="noreferrer">{link.title} <ExternalLink size={13}/></a>
            <span className="muted">Expires {studioDate(link.expires_at).toLocaleString()}</span>
            <div className="notes-controls">
              <button className="btn sm" onClick={() => copy(location.origin+linkPath(link.token),'Link copied')}>Copy link</button>
              <button className="btn ghost sm" onClick={() => revoke(link.token)} disabled={busy}>Revoke</button>
            </div>
          </div>)}
        </aside>
      </div>
    </> : !error && <p>Loading approved reviews…</p>}
  </section>
}
