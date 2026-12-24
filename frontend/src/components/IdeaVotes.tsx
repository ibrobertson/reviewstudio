import { useEffect, useMemo, useState } from 'react'
import type { TicketItem } from '../types'
import { ArrowBigUp, Lightbulb, RefreshCw } from 'lucide-react'
import { req } from '../api'
import { errorMessage } from '../utils'
import { DirectLink, directUrl, useJump } from './Discussion'

type Idea = {
  id: string
  project: string
  title: string
  votes: number
  mine: boolean
  shared: boolean
  can_publish: boolean
  can_withdraw: boolean
}

export function IdeaVotes({ project, refreshKey, target, tickets, showTicket }: {
  project: string; refreshKey: number; target?: string
  tickets: TicketItem[]; showTicket: (id: string) => void
}) {
  const accessible = useMemo(() => new Set(tickets.map(t => t.id)), [tickets])
  const [ideas, setIdeas] = useState<Idea[]>()
  const [order, setOrder] = useState('popular')
  const [refresh, setRefresh] = useState(0)
  const [busy, setBusy] = useState('')
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    req<{ideas: Idea[]}>('/api/ideas?project=' + encodeURIComponent(project), {signal:controller.signal})
      .then(data => { if (!controller.signal.aborted) { setIdeas(data.ideas); setError('') } })
      .catch(e => { if (!controller.signal.aborted) setError(errorMessage(e, 'Could not load ideas.')) })
    return () => controller.abort()
  }, [project, refresh, refreshKey])
  const update = async (idea: Idea, sharing = false) => {
    if (busy) return
    if (sharing && !window.confirm(idea.shared
      ? 'Withdraw this title from community voting? The original ticket stays in place.'
      : 'Share “' + idea.title + '” and its vote count with everyone who can comment across this game? Details, screenshots and replies stay private.')) return
    setBusy(idea.id)
    setError('')
    try {
      const body = sharing ? {shared: !idea.shared, title: idea.title} : {voted: !idea.mine}
      const updated = await req<Idea>('/api/ideas/' + encodeURIComponent(idea.id) + (sharing ? '/publication' : '/vote'),
        {method:'PUT', body:JSON.stringify(body)})
      setIdeas(old => old?.map(i => i.id === updated.id ? updated : i))
    } catch (e) { setError(errorMessage(e, 'Could not update this idea.')) }
    finally { setBusy('') }
  }
  const selected = target && ideas?.find(i => i.id === target)
  useJump(target ? 'idea-' + target : '', Boolean(selected))
  if (!error && !target && !ideas?.length) return null
  const rows = order === 'popular' ? [...(ideas || [])].sort((a,b) => b.votes - a.votes) : ideas || []
  return <section className="panel idea-votes" aria-label="Idea voting">
    <div className="vote-heading">
      <h2><Lightbulb size={17}/> Idea voting</h2>
      <select aria-label="Sort ideas" value={order} onChange={e => setOrder(e.target.value)}>
        <option value="popular">Most votes</option><option value="new">Newest</option>
      </select>
      <button className="btn ghost sm" disabled={!!busy} aria-label="Refresh votes" onClick={() => setRefresh(n => n+1)}><RefreshCw size={14}/></button>
    </div>
    <p className="muted">Share a title to invite votes from game commenters. Details and replies stay with the author and team.</p>
    {error && <p role="alert" className="error">{error}</p>}
    {target && ideas && !selected && <p role="status">This idea is unavailable or private.</p>}
    {rows.map(idea => <div key={idea.id} id={'idea-' + idea.id} tabIndex={-1} className="vote-row">
      <button className="vote-button" disabled={!!busy} aria-pressed={idea.mine}
        aria-label={(idea.mine ? 'Remove vote for ' : 'Upvote ') + idea.title} title={idea.mine ? 'Remove vote' : 'Upvote'}
        onClick={() => update(idea)}><ArrowBigUp size={18}/>{idea.votes}</button>
      <div className="vote-title"><strong>{idea.title}</strong>
        <span className="muted">{project === 'all' && idea.project + ' · '}{idea.shared ? 'Shared with game' : 'Author and team'}</span>
      </div>
      <div className="vote-tools">
        {accessible.has(idea.id) && <button className="btn ghost sm" onClick={() => showTicket(idea.id)}>Details</button>}
        {(idea.shared ? idea.can_withdraw : idea.can_publish) &&
          <button className="btn sm" disabled={!!busy} onClick={() => update(idea,true)}>
            {idea.shared ? 'Stop sharing' : 'Share for voting'}
          </button>}
        <DirectLink label="idea" url={directUrl({project:idea.project,view:'tickets',idea:idea.id})}/>
      </div>
    </div>)}
  </section>
}
