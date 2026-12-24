import { recipientLabel, type FeedbackRoute } from './feedback'
import { WorkOrderCard } from './WorkOrderCard'
import { ActionRow, OrderLink } from './OrderLink'
import { useEffect, useState } from 'react'
import { Activity, ArrowRight, ArrowUpRight, ChevronRight, Inbox, Signpost, Users } from 'lucide-react'
import { req, formatRelativeTime } from '../api'
import type { CommunityPost, ProjectOverviewPayload } from '../types'
import { errorMessage } from '../utils'
import { MarkdownView } from './MarkdownView'
import './overview.css'

type Counts = { total: number; done: number; open: number }
type Order = { wo: string; title: string; card?: import('../types').OrderCard }
type Summary = {
  milestone: {
    item_id: string
    title: string
    outcome_md: string
    work_orders: Counts
    accepted: number
    required: number
  } | null
  orders: Counts
  waiting: number
  checkouts: number
  session_active: boolean
  workers: (Order & { state: string; note: string; checked_out: boolean })[]
  feedback: (Order & FeedbackRoute & {
    id: number
    review_id: string
    round_label: string
    decision: string
    collected: boolean
    recipient: string
  })[]
  queued: number
  first: Order | null
}

export type Shortcut = 'all' | 'open' | 'dependencies' | 'session' | 'queue'
type Props = {
  project: string
  game?: string
  hubRefresh: number
  openFeed: (post?: string) => void
  refresh: number
  inbox: ProjectOverviewPayload | null
  activity: boolean
  navigate: (view: 'board' | 'needs' | 'team' | 'activity' | 'production', shortcut?: Shortcut) => void
  open: (id: string) => void
}

function Milestone({ item, visit }: { item: Summary['milestone']; visit: () => void }) {
  const work = item?.work_orders
  return (
    <section className="ov-card ov-goal">
      <div>
        <div className="ov-label"><Signpost size={16} /> Current milestone</div>
        <h2>{item ? <>{item.item_id} <span>/</span> {item.title}</> : 'No current milestone'}</h2>
        {item?.outcome_md && <MarkdownView text={item.outcome_md} />}
        <button className="ov-link" onClick={visit}>
          {item?.required ? 'View ' + item.required + ' required feature' + (item.required === 1 ? '' : 's') : 'View Roadmap'}
          <ArrowRight size={15} />
        </button>
      </div>
      {item && work && (
        <div className="ov-progress">
          <div><b>Work orders</b><span>{work.done} of {work.total} done</span></div>
          <div className="ov-track"><i style={{ width: (work.total ? work.done / work.total * 100 : 0) + '%' }} /></div>
          <div><b>Owner acceptance</b><span>{item.required ? item.accepted + ' of ' + item.required + ' required features' : 'No required features'}</span></div>
          {item.required > 0 && <div className="ov-segments" aria-hidden="true">
            {Array.from({ length: item.required }, (_, i) => <i key={i} className={i < item.accepted ? 'accepted' : ''} />)}
          </div>}
        </div>
      )}
    </section>
  )
}

function ActivityDetails({ data, navigate, open }: Pick<Props, 'navigate' | 'open'> & { data: Summary }) {
  const unconfirmed = data.workers.filter(w => w.state !== 'live')
  const linked = new Set(data.feedback.map(f => f.wo).filter(Boolean)).size
  return <>
    <div className="ov-metrics">
      <button className="ov-card" onClick={() => navigate('production', 'session')}>Producer session <ArrowUpRight size={15}/><b>{data.session_active ? 'Active' : 'Paused'}</b></button>
      <div className="ov-card">WOs with live workers<b>{data.workers.filter(w => w.state === 'live').length}</b></div>
      <div className="ov-card">WOs without a recent signal<b>{unconfirmed.length}</b></div>
      <button className="ov-card" onClick={() => navigate('team')}>Open checkouts <ArrowUpRight size={15}/><b>{data.checkouts}</b></button>
    </div>
    <h2>Pending feedback <small>{data.feedback.length}</small></h2>
    <p>All producers · {linked} linked work order{linked === 1 ? '' : 's'}. Feedback stays visible until processed, even after release.</p>
    <div className="ov-card">
      {!data.feedback.length && <p>No pending feedback.</p>}
      {data.feedback.map(f => f.card ? <WorkOrderCard key={f.id} card={f.card} id={f.wo} title={f.title}
        label={'Open feedback · ' + f.title} onClick={() => open(f.review_id)}
        meta={<span className="ov-meta">{f.round_label} · {f.decision.replaceAll('_', ' ')}{!f.round_live && ' · Earlier round'}
          <span className="ov-step">{f.next_step}</span>{recipientLabel(f, f.recipient)} · {f.collected ? 'Collected' : 'Awaiting pickup'}</span>} /> : <ActionRow label={'Open feedback · ' + f.title} className="ov-row" key={f.id} onClick={() => open(f.review_id)}>
        <span><span className="ov-meta"><strong>{f.wo ? <OrderLink wo={f.wo} /> : 'No WO'}</strong> {f.round_label} · {f.decision.replaceAll('_', ' ')}{!f.round_live && ' · Earlier round'}</span>
          {f.title}
          <span className="ov-step">{f.next_step}</span>
          <span className="ov-meta">{recipientLabel(f, f.recipient)} · {f.collected ? 'Collected' : 'Awaiting pickup'}</span>
        </span><ChevronRight size={16} />
      </ActionRow>)}
    </div>
    <h2>Worker activity</h2>
    {unconfirmed.length > 0 && <p>Without a recent signal · {unconfirmed.filter(w => w.checked_out).length} checked out · {unconfirmed.filter(w => !w.checked_out).length} without a checkout</p>}
    <div className="ov-card">
      {!data.workers.length && <p>No worker activity reported.</p>}
      {data.workers.map(w => w.card ? <WorkOrderCard key={w.wo} id={w.wo} title={w.title} card={w.card}
        onClick={() => navigate('team')} label={'Open checkouts · ' + w.wo}
        meta={<span className="ov-meta">Worker {w.state} · {w.note}</span>} /> : <div className="ov-row" key={w.wo}>
        <span><span className="ov-meta"><strong><OrderLink wo={w.wo} /></strong> {w.state} · {w.checked_out ? 'Checked out' : 'Not Checked Out'}</span>
          {w.title}<span className="ov-meta">{w.note}</span></span>
      </div>)}
    </div>
  </>
}

type Preview = Pick<CommunityPost, 'id' | 'title' | 'created_at' | 'author_name' | 'comment_count'>

function GameFeed({ game, hubRefresh, openFeed }: Pick<Props, 'hubRefresh' | 'openFeed'> & { game: string }) {
  const [posts, setPosts] = useState<Preview[] | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    const controller = new AbortController()
    req<{ posts: Preview[] }>('/api/community/latest?' + new URLSearchParams({ game }), { signal: controller.signal })
      .then(res => {
        if (controller.signal.aborted) return
        setPosts(res.posts)
        setFailed(false)
      })
      .catch(() => { if (!controller.signal.aborted) setFailed(true) })
    return () => controller.abort()
  }, [game, hubRefresh])
  return <section aria-label="Latest community posts">
    <h2><Users size={18} /> Community
      <button className="ov-link" onClick={() => openFeed()}>View game feed <ArrowRight size={15} /></button>
    </h2>
    <div className="ov-card">
      {failed ? <p role="status">Couldn’t refresh community posts.</p>
        : !posts ? <p>Loading posts…</p> : !posts.length && <p>No posts for {game} yet.</p>}
      {posts?.map(p => <button className="ov-row" key={p.id} onClick={() => openFeed(p.id)}>
        <span>{p.title}<span className="ov-meta">{p.author_name} · {formatRelativeTime(p.created_at)} · {p.comment_count} {p.comment_count === 1 ? 'comment' : 'comments'}</span></span>
        <ChevronRight size={16}/>
      </button>)}
    </div>
  </section>
}

export function Overview({ project, refresh, inbox, activity, navigate, open, game, hubRefresh, openFeed }: Props) {
  const [data, setData] = useState<Summary>()
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    const { signal } = controller
    let timer: number
    async function load() {
      try {
        const result = await req<Summary>('/api/projects/' + encodeURIComponent(project) + '/roadmap/summary', { signal })
        if (signal.aborted) return
        setData(result)
        setError('')
      } catch (e) {
        if (!signal.aborted) {
          setData(undefined)
          setError(errorMessage(e))
        }
      } finally {
        if (!signal.aborted) timer = window.setTimeout(load, 30000)
      }
    }
    load()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [project, refresh, retry])

  const queue = () => navigate('team', 'queue')
  const showActivity = () => navigate('activity')
  const waiting = inbox?.reviews_waiting || []
  const needs = inbox?.counts.needs_you
  return <div className="game-overview">
    <h1>{activity ? 'Producer activity' : 'Overview'}</h1>
    {error && <p role="alert">Couldn’t refresh game data. {error} <button className="btn" onClick={() => setRetry(n => n + 1)}>Retry</button></p>}
    {!data && !error && <p>Loading game data…</p>}
    {data && activity && <ActivityDetails data={data} open={open} navigate={navigate} />}
    {data && !activity && <>
      <Milestone item={data.milestone} visit={() => navigate('board')} />
      <div className="ov-metrics">
        {([
          ['Work orders', data.orders.total, () => navigate('production', 'all')],
          ['Open orders', data.orders.open, () => navigate('production', 'open')],
          ['Waiting on other WOs', data.waiting, () => navigate('production', 'dependencies')],
          ['Open checkouts', data.checkouts, () => navigate('team')],
        ] as const).map(([label, count, go]) =>
          <button key={label} className="ov-card" onClick={go}>{label}<ArrowUpRight size={15} /><b>{count}</b></button>)}
      </div>
      <div className="ov-panels">
        <section>
          <h2><Inbox size={19} /> Needs you {needs != null && <small>{needs}</small>}
            <button className="ov-link" onClick={() => navigate('needs')}>View all <ArrowRight size={15} /></button>
          </h2>
          <div className="ov-card">
            {waiting.slice(0, 3).map(r => <ActionRow label={'Open review · ' + r.title} className="ov-row" key={r.id} onClick={() => open(r.id)}>
              <span><span className="ov-meta"><strong>{r.work_order ? <OrderLink wo={r.work_order} /> : 'Review'}</strong> {r.round_label}</span>
                {r.work_order_title || r.title}</span><ChevronRight size={16} />
            </ActionRow>)}
            {needs === 0 && <p>You're caught up.</p>}
            {needs == null && <p>Review queue unavailable.</p>}
            {needs != null && needs > Math.min(waiting.length, 3) &&
              <button className="ov-row" onClick={() => navigate('needs')}>View remaining decisions <ChevronRight size={16}/></button>}
          </div>
        </section>
        <section>
          <h2><Activity size={19} /> Producer
            <button className="ov-link" onClick={showActivity}>Activity <ArrowRight size={15} /></button>
          </h2>
          <div className="ov-card ov-producer">
            <button className="ov-row" onClick={() => navigate('production', 'session')}>Session
              <span className={'ov-state' + (data.session_active ? ' active' : '')}>{data.session_active ? 'Active' : 'Paused'}</span>
            </button>
            <button className="ov-row" onClick={showActivity}>WOs with live workers <b>{data.workers.filter(w => w.state === 'live').length}</b></button>
            <button className="ov-row" onClick={showActivity}>Pending feedback <b>{data.feedback.length}</b></button>
            <button className="ov-row" onClick={queue}>Merge queue <b>{data.queued}</b></button>
            {data.first?.card ? <WorkOrderCard card={data.first.card} id={data.first.wo} title={data.first.title}
              onClick={queue} label={'Open merge queue · ' + data.first.title} /> : data.first && <ActionRow label={'Open merge queue · ' + data.first.title} className="ov-row" onClick={queue}>
              <span><span className="ov-meta"><strong><OrderLink wo={data.first.wo} /></strong></span>{data.first.title}</span><ChevronRight size={16} />
            </ActionRow>}
          </div>
        </section>
      </div>
    </>}
    {!activity && game && <GameFeed key={game} game={game} openFeed={openFeed} hubRefresh={hubRefresh} />}
  </div>
}
