import { producerLabel } from './components/CheckoutCard'
import { OrderLink, OrderNavigation } from './components/OrderLink'
import { IdeaVotes } from './components/IdeaVotes'
import { MyActivity } from './components/MyActivity'
import { ReleaseNotes } from './components/ReleaseNotes'
import './components/social.css'
import type { Focus } from './components/planning'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  Network,
  Map as MapIcon,
  AlertTriangle,
  ArrowRight,
  Bookmark,
  Box,
  Check,
  ChevronDown,
  ChevronRight,
  CircleHelp,
  ClipboardCopy,
  ClipboardList,
  Clock3,
  Columns2,
  FileText,
  Film,
  Grid2X2,
  Image as ImageIcon,
  Inbox,
  KeyRound,
  Layers,
  LayoutDashboard,
  List,
  Lock,
  LogOut,
  MonitorSmartphone,
  Menu,
  MessageCircle,
  Music,
  Plus,
  RefreshCw,
  Search,
  Shield,
  Users,
  Factory,
  Settings,
  Sparkles,
  Ticket,
  Trash2,
  X,
} from 'lucide-react'
import type {
  AuthState,
  CommunitySeed,
  DecisionItem,
  ProjectOverviewPayload,
  ProjectSummary,
  ProducerRequestNotice,
  BoardOrder,
  ReviewSummary,
  TicketItem,
} from './types'
import {
  api,
  canCommentPerm,
  canContributePerm,
  canDecidePerm,
  formatBytes,
  formatRelativeTime,
  formatRoleLabel,
  formatStatusLabel,
  statusPillClass,
} from './api'
import { copyTextToClipboard, errorMessage } from './utils'
import { ReviewOrderCard } from './components/ReviewOrderCard'
import { RecentlyViewed, useReviewLibrary } from './components/ReviewLibrary'
import type { LibraryPreferences } from './components/reviewPreferences'
import { groupReviews, orderId } from './components/reviewGroups'
import { ReviewDetail } from './components/ReviewDetail'
import { communitySeedFor, shareablesFor } from './communityShare'
import { CommunityComposer, CommunityView } from './components/CommunityView'
import { Timestamp } from './components/Timestamp'
import { CheckoutTag, holderLabel } from './components/CheckoutTag'
import { GameSetup } from './components/GameSetup'
import { Overview, type Shortcut } from './components/Overview'
import { TeamView } from './components/TeamView'
import { stuckReviewId } from './stuck'
import { BoardView } from './components/BoardView'
import { PlanningWorkspace } from './components/PlanningWorkspace'
import { TicketAssignment } from './components/TicketAssignment'
import { TicketModal } from './components/TicketModal'
import { CommandPalette } from './components/CommandPalette'
import { AuthScreen } from './components/AuthScreen'
import { AdminView } from './components/AdminView'
import { PasswordModal } from './components/PasswordModal'
import { DevicesModal } from './components/DevicesModal'
import { ReplyThread } from './components/ReplyThread'
import { DepartmentRequests } from './components/DepartmentRequests'
import { NotificationBell } from './components/NotificationBell'
import { KitUpdateBadge } from './components/KitUpdateBadge'
import { CatchupStrip } from './components/CatchupStrip'

type ViewId = 'overview' | 'activity' | 'needs' | 'reviews' | 'board' | 'documents' | 'team' | 'production' | 'setup' | 'tickets' | 'admin' | 'community' | 'mine' | 'releases'
type SortId = LibraryPreferences['sortBy']

interface RouteState {
  projectSlug: string
  communityPostId?: string | null
  commentId?: number | null
  hubGame?: string
  view: ViewId
  shortcut?: Shortcut
  wo?: string
  selectedReviewId: string | null
  feedback?: string
  idea?: string
  deptFilter: string
}

function readRouteFromUrl(): RouteState {
  const qs = new URLSearchParams(window.location.search)
  const v = qs.get('view')
  const view: ViewId =
    v === 'mine' || v === 'releases' ||
    v === 'reviews' || v === 'board' || v === 'documents' || v === 'team' || v === 'production' || v === 'setup' || v === 'tickets' || v === 'needs' || v === 'admin' || v === 'community' || v === 'activity' ? v : 'overview'
  const wo = view === 'production' && qs.get('project') && qs.get('project') !== 'all'
    ? orderId({ work_order: qs.get('wo') || '' }) : ''
  const section = wo ? null : qs.get('section')
  const shortcut = view === 'team' && section === 'queue' ? section :
    view === 'production' && (section === 'all' || section === 'open' || section === 'dependencies' || section === 'session')
      ? section : undefined
  return {
    projectSlug: qs.get('project') || '',
    communityPostId: view === 'community' ? qs.get('post') : null,
    commentId: view === 'community' && qs.get('post') && /^\d+$/.test(qs.get('comment') || '')
      ? Number(qs.get('comment')) || null : null,
    hubGame: view === 'community' ? qs.get('game') || '' : '',
    view, shortcut, wo,
    selectedReviewId: qs.get('review'),
    feedback: qs.get('review') && /^\d+$/.test(qs.get('feedback') || '') ? qs.get('feedback')! : '',
    idea: view === 'tickets' ? qs.get('idea') || '' : '',
    deptFilter: qs.get('dept') || '',
  }
}

function buildUrlFromRoute(r: RouteState): string {
  if (r.view === 'community' && r.communityPostId && !r.selectedReviewId) {
    const qs = new URLSearchParams({ view: 'community', post: r.communityPostId })
    if (r.commentId) qs.set('comment', String(r.commentId))
    return '/?' + qs
  }
  if (r.view === 'community' && r.hubGame && !r.selectedReviewId) {
    return '/?' + new URLSearchParams({ view: 'community', game: r.hubGame })
  }
  const qs = new URLSearchParams()
  if (r.projectSlug) qs.set('project', r.projectSlug)
  if (r.selectedReviewId) {
    qs.set('review', r.selectedReviewId)
    if (r.feedback) qs.set('feedback', r.feedback)
    if (r.view === 'reviews') {
      qs.set('view', 'reviews')
      if (r.deptFilter) qs.set('dept', r.deptFilter)
    }
  } else {
    if (r.view !== 'overview') qs.set('view', r.view)
    if (r.view === 'tickets' && r.idea) qs.set('idea', r.idea)
    if (r.wo && r.view === 'production') qs.set('wo', r.wo)
    if (r.shortcut && (r.view === 'production' || r.view === 'team')) qs.set('section', r.shortcut)
    if (r.view === 'reviews' && r.deptFilter) qs.set('dept', r.deptFilter)
  }
  return qs.toString() ? `/?${qs.toString()}` : '/'
}

const ROW_KINDS: DecisionItem['kind'][] = ['review', 'stuck']

function StuckDetails({ item, reviews }: { item: DecisionItem; reviews: ReviewSummary[] }) {
  const [order, setOrder] = useState<BoardOrder | null>()
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let active = true
    api.getBoard(item.project_slug).then(({ board }) => {
      const orders = Object.values(board.depts || {}).flatMap(dept => dept.orders || [])
      if (active) setOrder(orders.find(o => o.id === item.ref_id) || null)
    }).catch(() => { if (active) setFailed(true) })
    return () => { active = false }
  }, [item.project_slug, item.ref_id])
  const context = order?.context
  const note = reviews.find(r => r.project_slug === item.project_slug && r.id === item.review_id)?.note
  const meta = [order?.owner, order?.status, order?.gate].filter(Boolean).join(' · ')
  return <div className="stuck-details" aria-live="polite">
    {meta && <div className="row-meta">{meta}</div>}
    {context?.goal && <p><strong>Goal</strong>{context.goal}</p>}
    {context?.blocker && <p><strong>What needs attention</strong>{context.blocker}</p>}
    {context?.report && <p><strong>Latest report</strong>{context.report}</p>}
    {context?.feedback && <p><strong>User feedback</strong>{context.feedback}</p>}
    {context?.criteria && <details><summary>Acceptance criteria</summary>{context.criteria}</details>}
    {!context?.goal && !context?.report && note && <p><strong>Review note</strong>{note}</p>}
    {failed ? 'Couldn’t load the work order. Close and reopen to retry.'
      : order === undefined ? 'Loading work order…'
      : !note && !Object.values(context || {}).some(Boolean) ? 'No description was included in the last board update.' : null}
  </div>
}

export function NeedsYouRow({ item, reviews = [], onOpenReview, onAnswered }: {
  reviews?: ReviewSummary[]
  item: DecisionItem
  onOpenReview: (reviewId: string) => void
  onAnswered: (msg: string) => void
}) {
  const stuck = item.kind === 'stuck'
  const [expanded, setExpanded] = useState(false)
  const panel = 'stuck-' + item.id
  return (
    <div className="attention-entry">
      <div className="queue-row">
        <button type="button" className="attention-trigger"
          disabled={!stuck && !item.review_id}
          aria-expanded={stuck ? expanded : undefined}
          aria-controls={stuck ? panel : undefined}
          onClick={() => stuck ? setExpanded(!expanded) : onOpenReview(item.review_id)}>
          <span className={`queue-icon${stuck ? ' stuck' : ''}`}>{stuck ? <CircleHelp size={15} /> : <Inbox size={15} />}</span>
          <span style={{ minWidth: 0, flex: 1 }}>
            <span className="row-title">{item.title}</span>
            <span className="row-meta">
              <span className={`pill ${stuck ? 'red' : 'amber'}`}>{stuck ? 'Stuck' : 'Review'}</span>
              {item.ref_id && <span className="mono">{item.ref_id}</span>}
              {item.why && <span>{item.why}</span>}
            </span>
          </span>
          {stuck && <span className="btn sm">{expanded ? 'Close' : 'Resolve'}{expanded ? <ChevronDown size={12} /> : <ChevronRight size={12} />}</span>}
        </button>
        {item.review_id && (
          <button className="btn sm" onClick={() => onOpenReview(item.review_id)}>
            Open review <ArrowRight size={12} />
          </button>
        )}
      </div>
      {stuck && <div id={panel} hidden={!expanded}>
        {expanded && <StuckDetails item={item} reviews={reviews} />}
        <QuickDecisionCard item={item} onAnswered={onAnswered} onOpenReview={onOpenReview} />
      </div>}
    </div>
  )
}

function QuickDecisionCard({
  item,
  onAnswered,
  onOpenReview,
}: {
  item: DecisionItem
  onAnswered: (msg: string) => void
  onOpenReview: (reviewId: string) => void
}) {
  const defaultOpts =
    item.kind === 'proposal' && item.options.length === 0
      ? ['Approve', 'Decline']
      : item.kind === 'review' && item.options.length === 0
        ? ['Looks good', 'Changes needed']
        : item.options
  const initChoice =
    item.proposal_index >= 0 && defaultOpts[item.proposal_index]
      ? defaultOpts[item.proposal_index]
      : defaultOpts.length > 0
        ? ''
        : '__other'

  const [choice, setChoice] = useState(initChoice)
  const [other, setOther] = useState('')
  const [comment, setComment] = useState('')
  const [powWow, setPowWow] = useState(false)
  const [saving, setSaving] = useState(false)
  const [err, setErr] = useState('')

  useEffect(() => {
    setChoice(initChoice)
    setOther('')
    setComment('')
    setPowWow(false)
    setErr('')
  }, [item.id, initChoice])

  const submit = async (resolve = false) => {
    const ans = powWow ? 'POW WOW' : choice === '__other' ? other.trim() : choice
    if (saving || (!resolve && !powWow && !ans)) return
    setSaving(true)
    setErr('')
    try {
      await api.answerDecision(item.id, { answer: ans, comment: comment.trim(), pow_wow: powWow, resolve })
      onAnswered(resolve ? 'Stuck warning resolved' : powWow ? 'Moved to Pow Wow queue' : 'Decision saved')
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not save decision.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="decision-card">
      {item.kind === 'stuck' ? (
        <p className="muted" style={{ marginTop: 0 }}>
          Send instructions to the producer or mark this warning resolved. Resolving it leaves the work order and any review unchanged.
        </p>
      ) : <>
        <div className="row-meta" style={{ marginBottom: 6 }}>
          <span className={`pill ${item.kind === 'proposal' ? 'blue' : 'amber'}`}>
            {item.kind === 'proposal' ? 'Toolkit Proposal' : 'Decision'}
          </span>
          {item.ref_id && <span className="pill mono">{item.ref_id}</span>}
          {item.why && <span>{item.why}</span>}
          {item.review_id && (
            <button className="btn ghost sm" style={{ marginLeft: 'auto' }} onClick={() => onOpenReview(item.review_id)}>
              Open review <ArrowRight size={11} />
            </button>
          )}
        </div>
        <div className="row-title">{item.title}</div>

      </>}
      <div className="decision-opts" style={{ opacity: powWow ? 0.35 : 1, pointerEvents: powWow ? 'none' : 'auto' }}>
        {defaultOpts.map((opt, idx) => (
          <label className="option" key={idx}>
            <input
              type="radio"
              name={`dec-${item.id}`}
              checked={choice === opt}
              onChange={() => setChoice(opt)}
            />
            <span>
              {opt}{' '}
              {idx === item.proposal_index && <span className="pill green" style={{ marginLeft: 4 }}>Proposed</span>}
            </span>
          </label>
        ))}
        {defaultOpts.length > 0 ? (
          <label className="option">
            <input
              type="radio"
              name={`dec-${item.id}`}
              checked={choice === '__other'}
              onChange={() => setChoice('__other')}
            />
            <span>Other</span>
            {choice === '__other' && (
              <input
                type="text"
                placeholder="Type your decision..."
                value={other}
                onChange={(e) => setOther(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter') {
                    e.preventDefault()
                    submit()
                  }
                }}
                style={{ flex: 1, marginLeft: 6, padding: '4px 8px', fontSize: 12 }}
              />
            )}
          </label>
        ) : (
          <input
            type="text"
            placeholder="Write your reply..."
            value={other}
            onChange={(e) => {
              setChoice('__other')
              setOther(e.target.value)
            }}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault()
                submit()
              }
            }}
            style={{ padding: '7px 9px', fontSize: 12 }}
          />
        )}
      </div>

      <div className="decision-foot">
        <input
          type="text"
          placeholder="Optional comment..."
          value={comment}
          onChange={(e) => setComment(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') {
              e.preventDefault()
              submit()
            }
          }}
        />
        <label className="option" style={{ color: '#e8be63', fontWeight: 600 }}>
          <input type="checkbox" checked={powWow} onChange={(e) => setPowWow(e.target.checked)} />
          Pow Wow
        </label>
        <button
          className="btn primary sm"
          disabled={saving || (!powWow && (choice === '__other' ? !other.trim() : !choice))}
          onClick={() => submit()}
        >
          {saving ? 'Saving…' : item.kind === 'stuck' ? 'Send reply' : 'Save'} <ArrowRight size={12} />
        </button>
        {item.kind === 'stuck' && (
          <button className="btn sm" disabled={saving || powWow} onClick={() => submit(true)}>
            Mark resolved
          </button>
        )}
      </div>
      {err && <div style={{ color: 'var(--red)', fontSize: 11.5, marginTop: 6 }}>Save failed: {err}</div>}
    </div>
  )
}

function MediaPlaceholderIcon({ r }: { r: ReviewSummary }) {
  if (r.thumb_kind === 'video' || r.media_kinds.includes('video')) return <Film size={20} />
  if (r.media_kinds.includes('audio')) return <Music size={20} />
  if (r.media_kinds.includes('model3d')) return <Box size={20} />
  if (r.media_count === 0 && r.attachment_count > 0) return <FileText size={20} />
  return <ImageIcon size={20} />
}

function ReviewCheckout({ review, userId, refresh, showTag = true }: {
  showTag?: boolean
  review: ReviewSummary
  userId?: number | null
  refresh: (message: string) => Promise<void>
}) {
  const [busy, setBusy] = useState(false)
  const claim = review.active_claim
  if (!claim && (!review.can_contribute || ['blocked', 'done'].includes(review.work_order_stage || ''))) return null
  const mine = claim && claim.claimed_by_user_id === userId
  const canRelease = mine && !claim.claimed_by_key_id && claim.target_type === 'review' && claim.state === 'active'

  async function change() {
    if (busy) return
    setBusy(true)
    try {
      if (claim) {
        await api.releaseClaim(claim.id)
      } else {
        const result = await api.createClaim({ project_slug: review.project_slug, target_type: 'review', target_id: review.id })
        await refresh(result.claim.claimed_by_key_id
          ? `Checked out for 24 hours and assigned to ${result.claim.agent_name}.`
          : 'Checked out for you. Choose a default agent in Agent setup.')
        return
      }
      await refresh('Checkout released')
    } catch (ex) {
      await refresh(errorMessage(ex, 'Could not update checkout'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="review-checkout">
      {claim && showTag && <CheckoutTag claim={claim} />}
      {claim?.agent_name && showTag && <span className="muted">{claim.agent_name}</span>}
      {(!claim || canRelease) && (
        <button
          type="button"
          className={claim ? 'btn sm ghost' : 'btn sm'}
          disabled={busy}
          title={claim ? 'Release your checkout' : 'Check out this review for 24 hours'}
          onClick={(event) => { event.stopPropagation(); void change() }}
        >
          {!claim && <Lock size={12} />}
          {busy ? 'Updating…' : claim ? 'Release' : 'Check out'}
        </button>
      )}
    </div>
  )
}

export default function App() {
  const initialRoute = useMemo(() => readRouteFromUrl(), [])
  const [auth, setAuth] = useState<AuthState | null>(null)
  const [authLoading, setAuthLoading] = useState(true)
  const [shareError, setShareError] = useState('')

  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [projectsLoaded, setProjectsLoaded] = useState(false)
  const [projectSlug, setProjectSlug] = useState<string>(initialRoute.projectSlug)
  const [view, setView] = useState<ViewId>(initialRoute.view)
  const [shortcut, setShortcut] = useState(initialRoute.shortcut)
  const [orderScope, setOrderScope] = useState<{ project: string; focus: Focus } | undefined>(
    initialRoute.wo ? { project: initialRoute.projectSlug, focus: { wo: initialRoute.wo } } : undefined,
  )
  const focus = orderScope?.project === projectSlug ? orderScope.focus : undefined
  const setFocus = (next?: Focus, project = projectSlug) => setOrderScope(next && { project, focus: next })
  const focusedOrder = focus?.tree ? undefined : focus?.wo
  const [selectedReviewId, setSelectedReviewId] = useState<string | null>(initialRoute.selectedReviewId)
  const [feedback, setFeedback] = useState(initialRoute.feedback)
  const [idea, setIdea] = useState(initialRoute.idea)
  const [routeDept, setRouteDept] = useState(initialRoute.deptFilter || '')
  const [triage, setTriage] = useState(false)
  const [triageSkipped, setTriageSkipped] = useState<string[]>([])

  const [overview, setOverview] = useState<ProjectOverviewPayload | null>(null)
  const [reviews, setReviews] = useState<ReviewSummary[]>([])
  const [tickets, setTickets] = useState<TicketItem[]>([])
  const [connectionErr, setConnectionErr] = useState('')
  const [sseStatus, setSseStatus] = useState<'connecting' | 'connected' | 'error'>('connecting')

  const [startWithKeys, setStartWithKeys] = useState(false)

  // Library filters & display modes
  const { filters, search, setSearch, change, reset } = useReviewLibrary(auth?.user?.id, projectSlug)
  const { statusFilter, savedReviews, hideSuperseded, reviewMode, libraryLayout } = filters
  const deptFilter = routeDept || filters.department
  const resetLibrary = (patch?: Partial<LibraryPreferences>) => {
    setRouteDept('')
    reset(patch)
  }
  const [showRecent, setShowRecent] = useState(true)

  // Tickets view filters & screenshot preview
  const [ticketSearch, setTicketSearch] = useState('')
  const [ticketStatusFilter, setTicketStatusFilter] = useState('all')
  const [ticketPriorityFilter, setTicketPriorityFilter] = useState('all')
  const [ticketAreaFilter, setTicketAreaFilter] = useState('')
  const [previewTicketShot, setPreviewTicketShot] = useState<string | null>(null)

  // Refresh keys for child views
  const [boardRefreshKey, setBoardRefreshKey] = useState(0)
  const [detailRefreshKey, setDetailRefreshKey] = useState(0)

  // Modals & drawers
  const [passwordOpen, setPasswordOpen] = useState(false)
  const [passwordLater, setPasswordLater] = useState(false)
  const [devicesOpen, setDevicesOpen] = useState(false)
  const [producerRequests, setProducerRequests] = useState<ProducerRequestNotice[]>([])
  const [notifRefreshKey, setNotifRefreshKey] = useState(0)
  const [discussion, setDiscussion] = useState<{project: string; requestId: number}>()
  const [communityRefreshKey, setCommunityRefreshKey] = useState(0)
  const [communityPostId, setPostId] = useState(initialRoute.communityPostId ?? null)
  const [commentId, setCommentId] = useState(initialRoute.commentId ?? null)
  const setCommunityPostId = (id: string | null, comment: number | null = null) => {
    setPostId(id)
    setCommentId(comment)
  }
  const [hubGame, setHubGame] = useState(initialRoute.hubGame || '')
  const [composer, setComposer] = useState<{
    open: boolean
    seed?: CommunitySeed
  }>({ open: false })
  const [ticketModalCtx, setTicketModalCtx] = useState<{
    open: boolean
    mediaFilename?: string
    detailsPrefix?: string
  }>({ open: false })
  const [paletteOpen, setPaletteOpen] = useState(false)
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false)
  const [notice, setNotice] = useState<{ msg: string; actionLabel?: string; onAction?: () => void } | null>(null)

  const projectSlugRef = useRef(projectSlug)
  projectSlugRef.current = projectSlug
  const isPopStateRef = useRef(false)
  const hasMountedRef = useRef(false)
  const workspaceSeqRef = useRef(0)
  const workspaceAbortRef = useRef<AbortController | null>(null)
  const sseConnectedOnceRef = useRef(false)

  const flash = useCallback((msg: string, actionLabel?: string, onAction?: () => void) => {
    const obj = { msg, actionLabel, onAction }
    setNotice(obj)
    window.setTimeout(() => setNotice((cur) => (cur === obj ? null : cur)), actionLabel ? 6500 : 3200)
  }, [])

  // Bootstrap auth (handles ?share=<token> redemption OR cookie session check)
  useEffect(() => {
    let active = true
    const init = async () => {
      setAuthLoading(true)
      const qs = new URLSearchParams(window.location.search)
      const shareToken = qs.get('share')
      if (shareToken) {
        try {
          const res = await api.redeemShare(shareToken)
          if (!active) return
          setAuth(res.actor)
          setShareError('')
          if (res.target.project_slug) setProjectSlug(res.target.project_slug)
          if (res.target.review_id) {
            setSelectedReviewId(res.target.review_id)
          } else {
            setView('reviews')
          }
          setAuthLoading(false)
          return
        } catch (ex) {
          if (!active) return
          setShareError(String(ex).replace(/^Error:\s*\d+:\s*/, ''))
        }
      }
      try {
        const me = await api.getMe()
        if (!active) return
        setAuth(me)
      } catch (ex) {
        if (!active) return
        setConnectionErr(`Cannot reach ReviewStudio API: ${ex}`)
      } finally {
        if (active) setAuthLoading(false)
      }
    }
    init()
    return () => {
      active = false
    }
  }, [])

  const isSignedIn = Boolean(auth && auth.authenticated && !auth.needs_setup)
  useEffect(() => {
    if (view !== 'community' || selectedReviewId) setCommunityPostId(null)
  }, [view, selectedReviewId])
  const isSiteAdmin = Boolean((auth?.is_site_admin || auth?.is_owner) && isSignedIn)
  const canCreateProjects = Boolean((auth?.can_create_projects || isSiteAdmin) && isSignedIn)
  const ownedProjects = useMemo(() => projects.filter((p) => p.my_permission === 'owner'), [projects])
  const sharedProjects = useMemo(() => projects.filter((p) => p.my_permission !== 'owner'), [projects])
  const hasOwnedProjects = ownedProjects.length > 0 || (auth?.owned_projects?.length || 0) > 0 || isSiteAdmin
  const hasTeamProjects =
    hasOwnedProjects ||
    projects.some((p) => canContributePerm(p.my_permission)) ||
    (auth?.team_projects?.length || 0) > 0
  const canManageAccess =
    isSiteAdmin ||
    canCreateProjects ||
    hasOwnedProjects ||
    Boolean(auth?.can_use_api_keys) ||
    (auth?.manageable_projects?.length || 0) > 0 ||
    hasTeamProjects

  const activeProject = projects.find((p) => p.slug === projectSlug)
  const gameOwner = !!auth?.user?.id && activeProject?.owner_user_id === auth.user.id
  const activePerm =
    projectSlug === 'all'
      ? hasOwnedProjects
        ? 'owner'
        : hasTeamProjects
          ? 'contributor'
          : 'viewer'
      : activeProject?.my_permission || overview?.project.my_permission || (isSiteAdmin ? 'owner' : 'viewer')
  const isActiveProjectOwner = canDecidePerm(activePerm) || (projectSlug === 'all' && hasOwnedProjects)
  const isActiveProjectTeam = canContributePerm(activePerm) || isActiveProjectOwner
  const canViewSetup = !!auth?.user?.id && !!activeProject && canContributePerm(activeProject.my_permission)
  const canSubmitTicketOnActiveProject =
    isActiveProjectTeam ||
    activePerm === 'commenter' ||
    activePerm === 'trusted' ||
    (auth?.kind === 'share' && auth.share?.permission === 'commenter')

  // If user switches to a friend's game while on a team-only view, switch cleanly to reviews
  useEffect(() => {
    if (!isSignedIn || !projectsLoaded) return
    if (orderScope && orderScope.project !== projectSlug) {
      setOrderScope(undefined)
      if (view === 'production') {
        setView('reviews')
        flash('That work order belongs to another game.')
      }
      return
    }
    if ((projectSlug === 'all' || !projectSlug) && isActiveProjectTeam && (view === 'overview' || view === 'activity')) setView('needs')
    if (!isActiveProjectTeam && (view === 'overview' || view === 'activity' || view === 'needs' || view === 'team' || view === 'production' || view === 'board' || view === 'documents')) {
      setView('reviews')
    }
    if (!canViewSetup && view === 'setup') setView('reviews')
    if (view === 'releases' && !gameOwner) setView('reviews')
    if (view === 'mine' && !auth?.user?.id) setView('reviews')
    if (!canManageAccess && view === 'admin') {
      setView('reviews')
    }
  }, [isSignedIn, projectSlug, projectsLoaded, isActiveProjectTeam, canManageAccess, canViewSetup, view, orderScope, flash, gameOwner, auth?.user?.id])

  // Real browser history (pushState + popstate so Back/Forward work naturally!)
  useEffect(() => {
    if (!isSignedIn) return
    const nextUrl = buildUrlFromRoute({ projectSlug, view, shortcut, wo: focusedOrder, selectedReviewId, deptFilter, communityPostId, commentId, hubGame, feedback, idea })
    const curUrl = window.location.pathname + window.location.search
    if (!hasMountedRef.current) {
      hasMountedRef.current = true
      window.history.replaceState(null, '', nextUrl + (view === 'documents' ? window.location.hash : ''))
      return
    }
    if (isPopStateRef.current) {
      isPopStateRef.current = false
      return
    }
    if (nextUrl !== curUrl) {
      window.history.pushState(null, '', nextUrl)
    }
  }, [isSignedIn, projectSlug, selectedReviewId, view, shortcut, focusedOrder, deptFilter, communityPostId, commentId, hubGame, feedback, idea])

  useEffect(() => {
    const onPop = () => {
      isPopStateRef.current = true
      const r = readRouteFromUrl()
      if (r.projectSlug) setProjectSlug(r.projectSlug)
      setView(r.view)
      setCommunityPostId(r.communityPostId ?? null, r.commentId)
      if (!r.communityPostId) setHubGame(r.hubGame || '')
      setShortcut(r.shortcut)
      setFocus(r.wo ? { wo: r.wo } : undefined, r.projectSlug)
      setSelectedReviewId(r.selectedReviewId)
      setFeedback(r.feedback)
      setIdea(r.idea)
      setRouteDept(r.deptFilter)
      setTriage(false)
      // Ensure the flag cannot get stuck true if popped state matched current React state
      Promise.resolve().then(() => {
        isPopStateRef.current = false
      })
    }
    window.addEventListener('popstate', onPop)
    return () => window.removeEventListener('popstate', onPop)
  }, [])

  const loadProjects = useCallback(async () => {
    if (!isSignedIn) return
    try {
      const res = await api.getProjects()
      setProjects(res.projects)
      setProjectsLoaded(true)
      setProjectSlug((cur) => {
        if (cur && (cur === 'all' || res.projects.some((p) => p.slug === cur))) return cur
        return res.projects[0]?.slug || (isSiteAdmin ? 'all' : '')
      })
      setConnectionErr('')
    } catch (ex) {
      setConnectionErr(`Cannot reach ReviewStudio API: ${errorMessage(ex, 'Connection failed')}`)
    }
  }, [isSignedIn, isSiteAdmin])

  const loadWorkspace = useCallback(
    async (slug: string) => {
      if (!slug || !isSignedIn) return
      const seq = ++workspaceSeqRef.current
      workspaceAbortRef.current?.abort()
      const ctrl = new AbortController()
      workspaceAbortRef.current = ctrl
      try {
        const [ov, rv, tk] = await Promise.all([
          api.getOverview(slug, ctrl.signal).catch(() => null),
          api.getReviews({ project: slug }, ctrl.signal),
          api.getTickets(slug).catch(() => ({ tickets: [] as TicketItem[] })),
        ])
        if (seq !== workspaceSeqRef.current || ctrl.signal.aborted) return
        setOverview(ov)
        setReviews(rv.reviews)
        setTickets(tk.tickets)
        setConnectionErr('')
      } catch (ex) {
        if (ctrl.signal.aborted || seq !== workspaceSeqRef.current) return
        setConnectionErr(`Workspace sync failed: ${errorMessage(ex, 'Request failed')}`)
      }
    },
    [isSignedIn],
  )

  useEffect(() => {
    if (isSignedIn) loadProjects()
  }, [isSignedIn, loadProjects])

  const workspaceAvailable = projectsLoaded && (projectSlug === 'all' || !!activeProject || auth?.kind === 'share')
  useEffect(() => {
    if (isSignedIn && projectSlug && workspaceAvailable) loadWorkspace(projectSlug)
    return () => {
      workspaceAbortRef.current?.abort()
    }
  }, [isSignedIn, projectSlug, workspaceAvailable, loadWorkspace])

  const loadProjectsRef = useRef(loadProjects)
  loadProjectsRef.current = loadProjects
  const loadWorkspaceRef = useRef(loadWorkspace)
  loadWorkspaceRef.current = loadWorkspace
  const flashRef = useRef(flash)
  flashRef.current = flash

  // Single persistent SSE connection with debounced reloads & reconnect notification sync
  useEffect(() => {
    if (!isSignedIn) return
    setSseStatus('connecting')
    sseConnectedOnceRef.current = false
    let reloadTimer: number | null = null
    let pendingWorkspaceReload = false

    const scheduleReload = (needsWorkspace: boolean) => {
      if (needsWorkspace) pendingWorkspaceReload = true
      if (reloadTimer !== null) return
      reloadTimer = window.setTimeout(() => {
        reloadTimer = null
        const doWorkspace = pendingWorkspaceReload
        pendingWorkspaceReload = false
        loadProjectsRef.current()
        if (doWorkspace) {
          if (projectSlugRef.current) loadWorkspaceRef.current(projectSlugRef.current)
          setBoardRefreshKey((n) => n + 1)
          setDetailRefreshKey((n) => n + 1)
        }
      }, 250)
    }

    const es = new EventSource('/api/events')
    es.onopen = () => setSseStatus('connected')
    es.onerror = () => setSseStatus('error')
    es.onmessage = (ev) => {
      try {
        const msg = JSON.parse(ev.data)
        if (msg.type === 'connected') {
          setSseStatus('connected')
          if (sseConnectedOnceRef.current) {
            setNotifRefreshKey((n) => n + 1)
            scheduleReload(true)
          }
          sseConnectedOnceRef.current = true
          return
        }
        if (msg.type === 'community_updated') {
          setCommunityRefreshKey((n) => n + 1)
          return
        }
        if (msg.type === 'notification') {
          setNotifRefreshKey((n) => n + 1)
          return
        }
        if (msg.type) {
          const relevantToCurrent =
            !msg.project_slug ||
            !projectSlugRef.current ||
            projectSlugRef.current === 'all' ||
            msg.project_slug === projectSlugRef.current
          scheduleReload(relevantToCurrent)
          if (msg.type === 'review_created' && msg.review_id) {
            flashRef.current(`New review: ${msg.title || msg.review_id}`, 'Open →', () => {
              if (msg.project_slug && projectSlugRef.current !== 'all') {
                setProjectSlug(msg.project_slug)
              }
              setSelectedReviewId(msg.review_id)
              setTriage(false)
            })
          }
        }
      } catch {
        // ignore keepalives
      }
    }
    return () => {
      if (reloadTimer !== null) window.clearTimeout(reloadTimer)
      es.close()
    }
  }, [isSignedIn])

  // Global Cmd+K / Ctrl+K command palette shortcut (only when signed in & owner)
  useEffect(() => {
    if (!isSignedIn || !isActiveProjectOwner) return
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        setPaletteOpen((o) => !o)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [isSignedIn, isActiveProjectOwner])

  // Escape closes ticket screenshot preview modal
  useEffect(() => {
    if (!previewTicketShot) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setPreviewTicketShot(null)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [previewTicketShot])

  const projectName =
    projectSlug === 'all' ? 'My Games' : activeProject?.name || overview?.project.name || projectSlug || 'ReviewStudio'
  // Needs You: share a waiting review's pictures and clips to the Community Hub without opening it
  const shareReviewToCommunity = async (rid: string) => {
    try {
      const data = await api.getReview(rid)
      const visual = data.media.filter((m) => m.kind === 'image' || m.kind === 'video')
      const selected = visual.length
        ? visual.map((m) => `media:${m.id}`)
        : shareablesFor(data).slice(0, 1).map((x) => `${x.source}:${x.id}`)
      const game = projects.find((p) => p.slug === data.review.project_slug)?.name || projectName
      setComposer({ open: true, seed: communitySeedFor(data, game, selected) })
    } catch (err) {
      flash(err instanceof Error ? err.message : 'Could not load that review')
    }
  }
  const activeStorageUsed = activeProject?.storage_used_bytes ?? overview?.project.storage_used_bytes ?? 0
  const activeStorageQuotaMb = activeProject?.storage_quota_mb ?? overview?.project.storage_quota_mb ?? 0
  const storagePct =
    activeStorageQuotaMb > 0 ? Math.min(100, Math.round((activeStorageUsed / (activeStorageQuotaMb * 1024 * 1024)) * 100)) : 0
  const departments = overview?.departments || []
  const deptDefs = useMemo(
    () => departments.map((d) => ({ id: d.id, name: d.name, agents: d.agents })),
    [departments],
  )
  const deptName = useCallback(
    (id: string) => departments.find((d) => d.id === id)?.name || id,
    [departments],
  )

  const inbox = overview?.project.slug === projectSlug ? overview : null
  const waitingReviews = inbox?.reviews_waiting || []
  const needsCount = inbox?.counts.needs_you || 0
  const waitingIds = new Set(waitingReviews.map((r) => r.id))
  const pending = overview?.quick_decisions || []
  const producerAlerts = overview?.producer_alerts ?? pending.filter(d => d.kind === 'stuck')
  const boardItems = pending.filter(d => d.kind !== 'stuck')
  const otherRows = boardItems.filter(
    (d) => ROW_KINDS.includes(d.kind) && !(d.kind === 'review' && d.review_id && waitingIds.has(d.review_id)),
  )
  const legacyDecisions = boardItems.filter((d) => !ROW_KINDS.includes(d.kind))

  // Dynamic browser tab title with live Needs-You count
  useEffect(() => {
    const prefix = needsCount > 0 ? `(${needsCount}) ` : ''
    document.title = `${prefix}${projectName} · ReviewStudio`
  }, [needsCount, projectName])

  const openReview = (id: string, fromTriage = false, focusFeedback = '') => {
    setFeedback(focusFeedback)
    setSelectedReviewId(id)
    setTriage(fromTriage)
    if (fromTriage) setTriageSkipped([])
    setMobileMenuOpen(false)
  }

  const refreshAll = useCallback(
    async (msg?: string) => {
      if (msg) flash(msg)
      await loadProjects()
      if (projectSlug) await loadWorkspace(projectSlug)
      setBoardRefreshKey((n) => n + 1)
    },
    [flash, loadProjects, loadWorkspace, projectSlug],
  )

  const handleTriageNext = async () => {
    if (!projectSlug) return
    try {
      const ov = await api.getOverview(projectSlug)
      setOverview(ov)
      const remaining = ov.reviews_waiting.filter((r) => r.id !== selectedReviewId)
      const unskipped = remaining.filter((r) => !triageSkipped.includes(r.id))
      const next = unskipped[0] || remaining[0]
      if (next) {
        setSelectedReviewId(next.id)
      } else {
        setSelectedReviewId(null)
        setTriage(false)
        setTriageSkipped([])
        setView('needs')
        flash('Triage queue cleared!')
      }
      loadProjects()
    } catch (ex) {
      flash(errorMessage(ex, 'Could not load next review.'))
    }
  }

  const handleTriageSkip = () => {
    if (!selectedReviewId || waitingReviews.length <= 1) return
    const nextSkipped = Array.from(new Set([...triageSkipped, selectedReviewId]))
    setTriageSkipped(nextSkipped)
    const unskipped = waitingReviews.filter((r) => !nextSkipped.includes(r.id))
    if (unskipped.length > 0) {
      setSelectedReviewId(unskipped[0].id)
    } else {
      // Wrap around cleanly
      setTriageSkipped([selectedReviewId])
      const other = waitingReviews.find((r) => r.id !== selectedReviewId)
      if (other) setSelectedReviewId(other.id)
    }
  }

  const copyPowWowReviewPrompt = async (r: ReviewSummary) => {
    const pwQs =
      r.latest_feedback?.answers
        .filter((a) => a.pow_wow)
        .map((a) => `- ${a.question}${a.comment ? ` (${a.comment})` : ''}`) || []
    const text = [
      `Pow wow on review ${r.id} (${r.title}):`,
      ...(pwQs.length ? pwQs : ['(Flagged for discussion)']),
    ].join('\n')
    const ok = await copyTextToClipboard(text)
    flash(ok ? 'Pow Wow prompt copied to clipboard' : 'Could not copy to clipboard')
  }

  const agents = useMemo(
    () => Array.from(new Set(reviews.map((r) => r.agent).filter(Boolean))).sort(),
    [reviews],
  )

  const holders = useMemo(() => {
    const labels = new Map<number, string>()
    for (const { active_claim: claim } of reviews) {
      if (claim) labels.set(claim.claimed_by_user_id, holderLabel(claim))
    }
    return Array.from(labels).sort((a, b) => a[1].localeCompare(b[1]))
  }, [reviews])

  // A remembered agent or checkout holder may have left this project.
  const agentFilter = agents.includes(filters.agentFilter) ? filters.agentFilter : ''
  const holderFilter = isActiveProjectTeam && (!/^\d+$/.test(filters.holderFilter) ||
    holders.some(([id]) => String(id) === filters.holderFilter)) ? filters.holderFilter : ''
  const sortBy = !isActiveProjectTeam && filters.sortBy === 'holder' ? 'newest' : filters.sortBy

  const reviewGroups = useMemo(() => {
    const needle = search.trim().toLowerCase()
    const matchesHolder = ({ active_claim: claim }: ReviewSummary) => {
      if (!holderFilter) return true
      if (holderFilter === 'free') return !claim
      if (holderFilter === 'held') return !!claim
      if (holderFilter === 'mine') return !!claim && claim.claimed_by_user_id === auth?.user?.id
      return !!claim && String(claim.claimed_by_user_id) === holderFilter
    }
    const matchesSearch = (r: ReviewSummary) => {
      if (!needle) return true
      if (/^wo[-_ ]?\d+$/.test(needle)) return orderId(r) === orderId({ work_order: needle })
      const qText = (r.questions || []).map((x) => `${x.q} ${x.options.join(' ')}`).join(' ')
      if (r.active_claim && holderLabel(r.active_claim).toLowerCase().includes(needle)) return true
      return `${r.work_order_title || ''} ${r.title} ${r.id} ${r.work_order} ${r.dept} ${r.agent} ${r.note} ${r.thread_key} ${qText}`
        .toLowerCase()
        .includes(needle)
    }
    const matchesReview = (r: ReviewSummary) => {
      if (savedReviews && !r.bookmarked) return false
      if (statusFilter === 'all' && hideSuperseded && r.status === 'superseded') return false
      if (statusFilter !== 'all' && r.status !== statusFilter) return false
      if (deptFilter && r.dept !== deptFilter) return false
      if (agentFilter && r.agent !== agentFilter) return false
      return matchesHolder(r) && matchesSearch(r)
    }

    return groupReviews(reviews, matchesReview)
  }, [reviews, statusFilter, savedReviews, hideSuperseded, deptFilter, agentFilter, holderFilter, auth?.user?.id, search])

  // Games and shared libraries with no numbered orders should open on their reviews.
  const mode = reviewMode === 'orders' && !reviews.some(orderId) ? 'individual' : reviewMode
  const displayCards = useMemo(() => {
    const cards = [...reviewGroups[mode]]
    const attnRank = (s: string) =>
      s === 'needs_review' ? 0 : s === 'pow_wow' ? 1 : s === 'changes_requested' ? 2 : s === 'answered' ? 3 : 4

    cards.sort((a, b) => {
      if (sortBy === 'holder') {
        const left = a.lead.active_claim
        const right = b.lead.active_claim
        if (!!left !== !!right) return left ? -1 : 1
        if (left && right) {
          const order = holderLabel(left).localeCompare(holderLabel(right))
          if (order) return order
        }
      }
      if (sortBy === 'attention') {
        return attnRank(a.lead.status) - attnRank(b.lead.status) || b.lead.created_at.localeCompare(a.lead.created_at)
      }
      if (sortBy === 'updated') return b.lead.updated_at.localeCompare(a.lead.updated_at)
      if (sortBy === 'work_order') {
        return (a.lead.work_order || 'ZZZ').localeCompare(b.lead.work_order || 'ZZZ')
      }
      if (sortBy === 'redlines') {
        return b.lead.redline_count - a.lead.redline_count || b.lead.created_at.localeCompare(a.lead.created_at)
      }
      return b.lead.created_at.localeCompare(a.lead.created_at)
    })
    return cards
  }, [reviewGroups, mode, sortBy])

  const libraryNav = useMemo(() => {
    if (!selectedReviewId || triage || view !== 'reviews') return
    // Grouped cards also contain history that failed the active filters.
    const matches = new Set(reviewGroups.individual.map(group => group.lead.id))
    const ids = displayCards.flatMap(group => group.rounds.filter(r => matches.has(r.id)).map(r => r.id))
    const i = ids.indexOf(selectedReviewId)
    return i < 0 || ids.length < 2 ? undefined : { previous: ids[i - 1], next: ids[i + 1] }
  }, [displayCards, reviewGroups, selectedReviewId, triage, view])

  const filteredTickets = useMemo(() => {
    const q = ticketSearch.trim().toLowerCase()
    // Tickets created in the same second share a prefix. Prefer the exact ID
    // when following a Details link or returning from personal activity.
    const exact = q && tickets.find(t => t.id.toLowerCase() === q)
    return tickets.filter((t) => {
      if (ticketStatusFilter !== 'all' && t.status !== ticketStatusFilter) return false
      if (ticketPriorityFilter !== 'all' && t.priority !== ticketPriorityFilter) return false
      if (ticketAreaFilter && t.area !== ticketAreaFilter) return false
      if (exact) return t.id === exact.id
      if (q && !`${t.id} ${t.title} ${t.details} ${t.area} ${t.type} ${t.filed_as} ${t.review_id} ${t.author_name || ''}`.toLowerCase().includes(q)) {
        return false
      }
      return true
    })
  }, [tickets, ticketSearch, ticketStatusFilter, ticketPriorityFilter, ticketAreaFilter])

  const projectMilestones = useMemo(() => {
    const ms = new Set<string>()
    if (overview?.project.milestone) ms.add(overview.project.milestone)
    for (const d of departments) {
      for (const k of Object.keys(d.board?.by_milestone || {})) ms.add(k)
    }
    return Array.from(ms).sort()
  }, [overview, departments])

  const selectedSummary = reviews.find((r) => r.id === selectedReviewId)

  const navigateView = (nextView: ViewId, openKeys = false, section?: Shortcut) => {
    setFocus(undefined)
    setShortcut(section)
    window.scrollTo(0, 0)
    setStartWithKeys(openKeys)
    setIdea(undefined)
    setFeedback(undefined)
    setView(nextView)
    setSelectedReviewId(null)
    setTriage(false)
    if (nextView === 'reviews') setRouteDept('')
    setMobileMenuOpen(false)
  }

  const handleLogout = async () => {
    workspaceAbortRef.current?.abort()
    await api.logout().catch(() => {})
    setProjects([])
    setProducerRequests([])
    setFocus(undefined)
    setProjectsLoaded(false)
    setProjectSlug('')
    setCommunityPostId(null)
    setHubGame('')
    setReviews([])
    setTickets([])
    setOverview(null)
    setSelectedReviewId(null)
    setRouteDept('')
    setTriage(false)
    setTriageSkipped([])
    setPasswordOpen(false)
    setPasswordLater(false)
    setDevicesOpen(false)
    setPaletteOpen(false)
    setComposer({ open: false })
    setTicketModalCtx({ open: false })
    setPreviewTicketShot(null)
    setConnectionErr('')
    const me = await api.getMe().catch(() => null)
    setAuth(me)
  }

  // Gate rendering AFTER all hooks!
  if (authLoading) {
    return (
      <div className="auth-shell">
        <p className="muted">Loading ReviewStudio…</p>
      </div>
    )
  }

  if (!auth || auth.needs_setup || !auth.authenticated) {
    return (
      <AuthScreen
        needsSetup={Boolean(auth?.needs_setup)}
        shareError={shareError}
        onAuthenticated={(actor) => {
          setAuth(actor)
          setShareError('')
        }}
      />
    )
  }

  const approvals = producerRequests.filter(r =>
    projects.some(p => p.slug === r.project_slug && p.owner_user_id === auth.user?.id))
  const approvalGames = [...new Set(approvals.map(r => r.project_slug))]
  const gameName = (slug: string) => projects.find(p => p.slug === slug)?.name || slug
  const openRequests = (slug: string) => {
    setProjectSlug(slug)
    navigateView('production', false, 'session')
    setBoardRefreshKey(n => n + 1)
  }
  const singleGame = isActiveProjectTeam && !!activeProject
  const homeView = singleGame ? 'overview' : isActiveProjectTeam ? 'needs' : 'reviews'
  return (
    <OrderNavigation.Provider value={{
      project: projectSlug,
      canVisit: slug => projects.some(p => p.slug === slug && canContributePerm(p.my_permission)),
      visit: (slug, wo) => {
        setProjectSlug(slug)
        navigateView('production')
        setFocus({ wo }, slug)
      },
    }}>
    <div className="app">
      {/* Mobile drawer backdrop */}
      {mobileMenuOpen && (
        <div className="mobile-drawer-backdrop" onClick={() => setMobileMenuOpen(false)} />
      )}

      {/* Sidebar */}
      <aside className={`sidebar ${mobileMenuOpen ? 'open' : ''}`}>
        <div className="brand">
          <a
            className="brand-link"
            aria-label="ReviewStudio home"
            title={isActiveProjectTeam ? 'Home · Needs You' : 'Home · Shared Reviews'}
            href={buildUrlFromRoute({ projectSlug, view: homeView, selectedReviewId: null, deptFilter: '' })}
            onClick={(event) => {
              if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return
              // Follow the actual link on the home screen so a click refreshes it.
              if (!selectedReviewId && view === homeView && !deptFilter) return
              event.preventDefault()
              navigateView(homeView)
              window.scrollTo(0, 0)
            }}
          >
            <span className="brand-mark">R</span>
            <span className="brand-name">Review<span className="brand-studio">STUDIO</span></span>
          </a>
          <button
            className="btn ghost sm mobile-only"
            style={{ marginLeft: 'auto' }}
            onClick={() => setMobileMenuOpen(false)}
            aria-label="Close navigation"
          >
            <X size={15} />
          </button>
        </div>

        <div className="workspace">
          <div className="workspace-icon">{projectName.slice(0, 1).toUpperCase()}</div>
          <div className="workspace-body">
            <select
              aria-label="Project switcher"
              value={projectSlug}
              onChange={(e) => {
                setFocus(undefined)
                setProjectSlug(e.target.value)
                setIdea(undefined)
                setSelectedReviewId(null)
                setRouteDept('')
                setMobileMenuOpen(false)
              }}
            >
              {ownedProjects.length > 0 && (
                <optgroup label="My Games">
                  {ownedProjects.map((p) => (
                    <option key={p.slug} value={p.slug}>
                      {p.name}
                      {p.needs_you_count > 0 ? ` (${p.needs_you_count})` : ''}
                    </option>
                  ))}
                  {ownedProjects.length > 1 && <option value="all">All My Games</option>}
                </optgroup>
              )}
              {sharedProjects.length > 0 && (
                <optgroup label="Friends' Games">
                  {sharedProjects.map((p) => (
                    <option key={p.slug} value={p.slug}>
                      {p.name}{p.owner_display_name ? ` — ${p.owner_display_name}` : ''}
                    </option>
                  ))}
                </optgroup>
              )}
              {projects.length === 0 && <option value="">No games yet</option>}
            </select>
            <small>
              {activePerm === 'owner'
                ? inbox?.project.milestone
                  ? `Milestone ${inbox.project.milestone}`
                  : 'Game Owner'
                : auth.kind === 'share'
                  ? `Shared link (${auth.share?.permission || 'viewer'})`
                  : `${activeProject?.owner_display_name ? `${activeProject.owner_display_name}'s game · ` : ''}${formatRoleLabel(activePerm)}`}
            </small>
            {isActiveProjectOwner && activeStorageQuotaMb > 0 && (
              <div className="sidebar-storage" style={{ marginTop: 5 }} title={`Storage used: ${formatBytes(activeStorageUsed)} of ${activeStorageQuotaMb} MB limit`}>
                <div className="progress-track" style={{ height: 4 }}>
                  <div
                    className="progress-fill"
                    style={{
                      width: `${storagePct}%`,
                      background: storagePct >= 90 ? 'var(--red)' : storagePct >= 75 ? 'var(--amber)' : undefined,
                    }}
                  />
                </div>
                <div className="mono muted" style={{ fontSize: 10, marginTop: 2 }}>
                  {formatBytes(activeStorageUsed)} / {activeStorageQuotaMb} MB
                </div>
              </div>
            )}
          </div>
        </div>

        <div className="sidebar-section">
          <div className="sidebar-label">Workspace</div>
          {(isActiveProjectTeam
            ? ([
                ...(singleGame ? ([['overview', 'Overview', LayoutDashboard, 0]] as const) : []),
                ['board', 'Roadmap', MapIcon, 0],
                ...(singleGame ? ([
                  ['production', 'Production', Factory, 0],
                  ['team', 'Checkouts', Users, activeProject.active_claims_count || 0],
                ] as const) : []),
                ['reviews', 'All Reviews', Grid2X2, inbox?.counts.total_reviews || reviews.length],
                ...(singleGame ? ([['documents', 'Documents', FileText, 0]] as const) : []),
                ['tickets', 'Tickets & Ideas', Ticket, tickets.filter((t) => t.status === 'inbox').length],
              ] as const)
            : ([
                ['reviews', 'Shared Reviews', Grid2X2, reviews.length],
                ...(canSubmitTicketOnActiveProject
                  ? ([['tickets', 'My Ideas', Ticket, tickets.length]] as const)
                  : []),
              ] as const)
          ).map(([id, label, Icon, badge]) => (
            <button
              key={id}
              className={`nav-item ${view === id && !selectedReviewId ? 'active' : ''}`}
              onClick={() => navigateView(id)}
            >
              <Icon />
              <span>{label}</span>
              {badge > 0 && (
                <span className="count mono">{badge}</span>
              )}
            </button>
          ))}
          {(auth.kind === 'owner' || auth.kind === 'friend') && (
            <button
              className={`nav-item ${view === 'community' && !selectedReviewId ? 'active' : ''}`}
              onClick={() => navigateView('community')}
            >
              <Users />
              <span>Community Hub</span>
            </button>
          )}
          {auth.user?.id && (auth.kind === 'owner' || auth.kind === 'friend') && (
            <button className={`nav-item ${view === 'mine' && !selectedReviewId ? 'active' : ''}`} onClick={() => navigateView('mine')}>
              <Clock3 /> My activity
            </button>
          )}
          {gameOwner && (
            <button className={`nav-item ${view === 'releases' && !selectedReviewId ? 'active' : ''}`} onClick={() => navigateView('releases')}>
              <ClipboardList /> Release notes
            </button>
          )}
          {canViewSetup && (
            <button className={`nav-item ${view === 'setup' && !selectedReviewId ? 'active' : ''}`} onClick={() => navigateView('setup')}>
              <Settings /> Game Setup
            </button>
          )}
          {canManageAccess && (
            <button
              className={`nav-item ${view === 'admin' && !selectedReviewId ? 'active' : ''}`}
              onClick={() => navigateView('admin')}
            >
              <Shield />
              <span>{isSiteAdmin ? 'Admin & Sharing' : hasOwnedProjects || (auth?.manageable_projects?.length || 0) > 0 ? 'My Games & Keys' : 'Agent API Keys'}</span>
            </button>
          )}
        </div>

        {isActiveProjectTeam && (
          <div className="sidebar-section quick-access">
            <div className="sidebar-label">Quick access</div>
            <button className={`nav-item ${view === 'needs' && !selectedReviewId ? 'active' : ''}`} onClick={() => navigateView('needs')}>
              <Inbox /> Needs You {needsCount > 0 && <span className="count mono alert">{needsCount}</span>}
            </button>
            {singleGame && <>
              <button className="nav-item" onClick={() => navigateView('production', false, 'dependencies')}>
                <Network /> Dependencies
              </button>
              <button className={`nav-item ${view === 'activity' && !selectedReviewId ? 'active' : ''}`} onClick={() => navigateView('activity')}>
                <Activity /> Producer activity
              </button>
            </>}
          </div>
        )}

        <div className="sidebar-foot">
          <span
            className={`live-dot ${sseStatus === 'error' ? 'offline' : sseStatus === 'connecting' ? 'connecting' : ''}`}
            title={`SSE stream: ${sseStatus}`}
          />
          <div style={{ minWidth: 0, flex: 1 }}>
            <div style={{ fontSize: 11.5, fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {auth.user?.display_name || (auth.kind === 'share' ? 'Guest Link' : 'ReviewStudio')}
            </div>
            <span className="muted" style={{ fontSize: 10.5 }}>
              {isSiteAdmin
                ? 'Site Admin'
                : auth.kind === 'friend'
                  ? `@${auth.user?.username} · ${canCreateProjects ? 'Creator' : 'Friend'}`
                  : `Guest · ${auth.share?.permission || 'viewer'}`}
            </span>
          </div>
          {auth.user && (auth.kind === 'owner' || auth.kind === 'friend') && (
            <button
              className="btn ghost sm"
              onClick={() => setPasswordOpen(true)}
              title="Change password"
              aria-label="Change password"
            >
              <KeyRound size={13} />
            </button>
          )}
          {auth.user && (auth.kind === 'owner' || auth.kind === 'friend') && (
            <button
              className="btn ghost sm"
              onClick={() => setDevicesOpen(true)}
              title="Signed-in devices"
              aria-label="Signed-in devices"
            >
              <MonitorSmartphone size={13} />
            </button>
          )}
          <button className="btn ghost sm" onClick={handleLogout} title="Sign out">
            <LogOut size={13} />
          </button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="main">
        <header className="topbar">
          <button
            className="btn ghost sm mobile-only"
            onClick={() => setMobileMenuOpen(true)}
            aria-label="Open menu"
          >
            <Menu size={17} />
          </button>

          <div className="crumb">
            {projectName} <span style={{ padding: '0 6px', color: '#555b61' }}>/</span>{' '}
            <strong>
              {selectedReviewId
                ? selectedSummary?.work_order_title || selectedSummary?.title || selectedReviewId
                : view === 'overview' ? 'Overview'
                : view === 'mine' ? 'My activity'
                : view === 'releases' ? 'Release notes'
                : view === 'activity' ? 'Producer activity'
                : view === 'needs'
                  ? 'Needs You'
                  : view === 'reviews'
                    ? deptFilter
                      ? `Reviews: ${deptName(deptFilter)}`
                      : isActiveProjectTeam
                        ? 'All Reviews'
                        : 'Shared Reviews'
                    : view === 'community'
                      ? 'Community Hub'
                      : view === 'team' ? 'Checkouts'
                      : view === 'production' ? 'Production'
                      : view === 'setup' ? 'Game Setup'
                      : view === 'documents' ? 'Document Library'
                      : view === 'board'
                      ? 'Roadmap'
                      : view === 'admin'
                        ? isSiteAdmin
                          ? 'Admin & Sharing'
                          : 'My Games & Keys'
                        : isActiveProjectTeam
                          ? 'Tickets & Ideas'
                          : 'My Ideas'}
            </strong>
          </div>

          <div className="top-actions">
            {auth.user && (auth.kind === 'owner' || auth.kind === 'friend') && (
              <KitUpdateBadge onOpen={(game) => {
                if (game && projectSlug !== game) setProjectSlug(game)
                navigateView('admin', true)
              }} />
            )}
            {auth.user && (auth.kind === 'owner' || auth.kind === 'friend') && (
              <NotificationBell
                refreshKey={notifRefreshKey}
                onRequests={setProducerRequests}
                onOpen={(n) => {
                  if (n.target_type === 'department_request') {
                    setDiscussion({project: n.project_slug, requestId: Number(n.target_id)})
                    return
                  }
                  if (n.target_type === 'community') {
                    navigateView('community')
                    setCommunityPostId(n.target_id, n.community_comment_id)
                    return
                  }
                  if (n.project_slug && projectSlug !== 'all' && projectSlug !== n.project_slug) setProjectSlug(n.project_slug)
                  if (n.review_id) {
                    openReview(n.review_id, false, n.target_type === 'feedback' ? n.target_id : '')
                  } else {
                    setSelectedReviewId(null)
                    setView('tickets')
                  }
                }}
              />
            )}
            {discussion && auth.user && <DepartmentRequests {...discussion} close={() => setDiscussion(undefined)}
              reload={() => setBoardRefreshKey(n => n+1)}/>}
            {isActiveProjectOwner && (
              <button
                className="search-trigger"
                onClick={() => setPaletteOpen(true)}
                title="Open Command Palette (⌘K)"
              >
                <Search size={13} />
                <span>Jump or search…</span>
                <kbd>⌘K</kbd>
              </button>
            )}
            {isActiveProjectOwner && waitingReviews.length > 0 && (
              <button className="btn" onClick={() => openReview(waitingReviews[0].id, true)}>
                <Sparkles size={13} color="var(--orange)" /> <span className="btn-label">Start Triage</span>{' '}
                <span className="mono">{waitingReviews.length}</span>
              </button>
            )}
            {canSubmitTicketOnActiveProject && (
              <button className="btn primary" onClick={() => setTicketModalCtx({ open: true })}>
                <Plus size={14} /> <span className="btn-label">{isActiveProjectOwner ? 'Ticket' : 'Suggest Idea'}</span>
              </button>
            )}
          </div>
        </header>

        {approvals.length > 0 && (
          <div className="producer-notice" role="region" aria-label="Producer approvals">
            <div role="status">
              <strong>{approvals.length === 1 ? 'Producer approval needed' : approvals.length + ' producer requests'}</strong>
              <span>{approvalGames.length === 1
                ? gameName(approvalGames[0]) + (approvals.length === 1 ? ' · ' + producerLabel(approvals[0].client) + ' · #' + approvals[0].id : '')
                : approvalGames.length + ' games awaiting your decision'}</span>
            </div>
            {approvalGames.length === 1 ? (
              <button className="btn sm" onClick={() => openRequests(approvalGames[0])}>
                Review <ArrowRight size={14} />
              </button>
            ) : (
              <select aria-label="Review requests by game" value="" onChange={e => openRequests(e.target.value)}>
                <option value="" disabled>Review by game</option>
                {approvalGames.map(slug => <option key={slug} value={slug}>{gameName(slug)}</option>)}
              </select>
            )}
          </div>
        )}
        {connectionErr && (
          <div className="conn-banner">
            <AlertTriangle size={14} />
            <span style={{ flex: 1 }}>{connectionErr}</span>
            <button className="btn sm" onClick={() => refreshAll()}>
              <RefreshCw size={12} /> Retry
            </button>
          </div>
        )}

        {selectedReviewId ? (
          <ReviewDetail
            key={selectedReviewId}
            reviewId={selectedReviewId}
            focusFeedback={feedback}
            libraryNav={libraryNav}
            projectName={projectName}
            deptName={deptName}
            auth={auth}
            refreshKey={detailRefreshKey}
            triage={triage}
            triageRemaining={waitingReviews.length}
            onBack={() => {
              setSelectedReviewId(null)
              setTriage(false)
            }}
            onOpenReview={(id) => openReview(id, false)}
            onTriageNext={handleTriageNext}
            onTriageSkip={handleTriageSkip}
            onMutated={(msg) => refreshAll(msg)}
            onShareToCommunity={(seed) => setComposer({ open: true, seed })}
            onCreateTicket={(opts) =>
              setTicketModalCtx({
                open: true,
                mediaFilename: opts?.mediaFilename,
                detailsPrefix: opts?.detailsPrefix,
              })
            }
          />
        ) : (
          <div className="content">
            {view === 'releases' && gameOwner && <ReleaseNotes key={projectSlug} project={projectSlug} />}
            {view === 'mine' && auth.user?.id && <MyActivity key={auth.user.id} open={item => {
              if (item.post_id) {
                navigateView('community')
                setHubGame('')
                setCommunityPostId(item.post_id, item.comment_id)
                return
              }
              if (item.project) setProjectSlug(item.project)
              if (item.review_id) openReview(item.review_id, false, item.feedback_id)
              if (item.ticket_id) {
                setTicketSearch(item.ticket_id)
                setTicketAreaFilter('')
                setTicketPriorityFilter('all')
                setTicketStatusFilter('all')
                navigateView('tickets')
              }
            }} />}
            {view === 'community' && (
              <CommunityView
                auth={auth}
                game={hubGame}
                setGame={setHubGame}
                currentGame={activeProject?.name || ''}
                openId={communityPostId}
                commentId={commentId}
                setOpenId={setCommunityPostId}
                refreshKey={communityRefreshKey}
                onCompose={() => setComposer({ open: true, seed: hubGame ? { game: hubGame } : undefined })}
                onFlash={(m) => flash(m)}
              />
            )}

            {singleGame && (view === 'overview' || view === 'activity') && (
              <Overview key={projectSlug} project={projectSlug} refresh={boardRefreshKey} inbox={inbox}
                activity={view === 'activity'} open={openReview}
                game={auth.user?.id ? activeProject?.name : undefined} hubRefresh={communityRefreshKey}
                openFeed={post => {
                  navigateView('community')
                  setHubGame(activeProject?.name || '')
                  setCommunityPostId(post || null)
                }}
                navigate={(target, section) => navigateView(target, false, section)} />
            )}

            {/* VIEW 1: NEEDS YOU */}
            {view === 'needs' && (
              <>
                <div className="page-title">
                  <div>
                    <div className="eyebrow">{projectName} / INBOX</div>
                    <h1>Needs You</h1>
                    <p className="subtitle">
                      Reviews and questions waiting for your direction.
                    </p>
                  </div>
                  {overview?.project.milestone && (
                    <div className="date mono">{projectName.toUpperCase()} · {overview.project.milestone}</div>
                  )}
                </div>

                {projectSlug !== 'all' && (
                  <CatchupStrip
                    key={projectSlug}
                    projectSlug={projectSlug}
                    onOpenReview={(id) => openReview(id)}
                    onOpenView={(v) => navigateView(v)}
                  />
                )}

                {waitingReviews.length > 0 ? (
                  <div className="hero">
                    <div className="hero-icon"><Sparkles size={18} /></div>
                    <div>
                      <h2>{waitingReviews.length} review{waitingReviews.length === 1 ? '' : 's'} waiting for your input</h2>
                      <p>Step through them back-to-back in Triage Mode using J/K, 1–5, P (Pow Wow), S (Skip), and ⌘↵.</p>
                    </div>
                    <button className="btn primary" onClick={() => openReview(waitingReviews[0].id, true)}>
                      Review Next ({waitingReviews.length}) <ArrowRight size={13} />
                    </button>
                  </div>
                ) : (
                  <div className="hero calm">
                    <div className="hero-icon"><Check size={18} /></div>
                    <div>
                      <h2>All reviews caught up</h2>
                      <p>
                        {needsCount > 0
                          ? `You still have ${needsCount} item${needsCount === 1 ? '' : 's'} below.`
                          : 'Nothing needs your attention right now.'}
                      </p>
                    </div>
                  </div>
                )}

                {/* Pow Wow Queue */}
                {((overview?.pow_wow_reviews.length || 0) + (overview?.pow_wow_decisions.length || 0)) > 0 && (
                  <>
                    <div className="section-head">
                      <MessageCircle size={15} color="var(--amber)" />
                      <h2>Pow Wow Queue</h2>
                      <span className="subcount mono">
                        {(overview?.pow_wow_reviews.length || 0) + (overview?.pow_wow_decisions.length || 0)}
                      </span>
                    </div>
                    <div className="queue">
                      {overview?.pow_wow_decisions.map((d) => (
                        <div className="queue-row" key={`pw-d-${d.id}`}>
                          <div className="queue-icon"><MessageCircle size={15} /></div>
                          <div style={{ minWidth: 0, flex: 1 }}>
                            <div className="row-title">{d.title}</div>
                            <div className="row-meta">
                              <span className="pill amber">Pow Wow</span>
                              {d.ref_id && <span className="mono">{d.ref_id}</span>}
                              <span>Talk it through with the producer</span>
                            </div>
                          </div>
                          <div className="row-actions">
                            <button
                              className="btn ghost sm"
                              onClick={async () => {
                                const ok = await copyTextToClipboard(`Pow wow on ${d.ref_id || d.title}: ${d.title}`)
                                flash(ok ? 'Pow Wow prompt copied' : 'Could not copy to clipboard')
                              }}
                              title="Copy prompt for chat"
                            >
                              <ClipboardCopy size={12} /> Copy
                            </button>
                            <button
                              className="btn ghost sm"
                              onClick={async () => {
                                try {
                                  await api.answerDecision(d.id, { answer: 'Resolved in chat', resolve: true })
                                  refreshAll('Marked Pow Wow resolved')
                                } catch (ex) {
                                  flash(errorMessage(ex, 'Could not resolve Pow Wow.'))
                                }
                              }}
                            >
                              Mark resolved
                            </button>
                            {d.review_id && (
                              <button className="btn sm" onClick={() => openReview(d.review_id)}>
                                Open <ArrowRight size={12} />
                              </button>
                            )}
                          </div>
                        </div>
                      ))}
                      {overview?.pow_wow_reviews.map((r) => (
                        <div className="queue-row" key={`pw-r-${r.id}`}>
                          <div className="queue-icon"><MessageCircle size={15} /></div>
                          <div style={{ minWidth: 0, flex: 1 }}>
                            <div className="row-title">{r.work_order_title || r.title}</div>
                            <div className="row-meta">
                              <span className="pill amber">Pow Wow</span>
                              <span>{deptName(r.dept)}</span>
                              {r.agent && <span>· {r.agent}</span>}
                              <span>· {formatRelativeTime(r.updated_at)}</span>
                              <span>· Talk it through with the producer</span>
                            </div>
                          </div>
                          <div className="row-actions">
                            <button
                              className="btn ghost sm"
                              onClick={() => copyPowWowReviewPrompt(r)}
                              title="Copy Pow Wow prompt for chat"
                            >
                              <ClipboardCopy size={12} /> Copy
                            </button>
                            <button
                              className="btn ghost sm"
                              onClick={async () => {
                                try {
                                  await api.updateReview(r.id, { status: 'approved' })
                                  refreshAll('Marked Pow Wow review resolved')
                                } catch (ex) {
                                  flash(errorMessage(ex, 'Could not resolve review.'))
                                }
                              }}
                            >
                              Mark resolved
                            </button>
                            <button className="btn sm" onClick={() => openReview(r.id)}>
                              Open <ArrowRight size={12} />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </>
                )}

                {/* Reviews Waiting (full-row clickable!) */}
                {waitingReviews.length > 0 && (
                  <>
                    <div className="section-head">
                      <Inbox size={15} color="var(--red)" />
                      <h2>Reviews Waiting on You</h2>
                      <span className="subcount mono">{waitingReviews.length}</span>
                      <button
                        className="right"
                        onClick={() => {
                          resetLibrary({ statusFilter: 'needs_review' })
                          setView('reviews')
                        }}
                      >
                        View all <ChevronRight size={13} />
                      </button>
                    </div>
                    <div className="review-list">
                      {waitingReviews.map((r) => (
                        <div
                          className="review-row clickable"
                          key={r.id}
                          onClick={() => openReview(r.id)}
                          role="button"
                          tabIndex={0}
                          onKeyDown={(e) => {
                            if (e.key === 'Enter' || e.key === ' ') {
                              e.preventDefault()
                              openReview(r.id)
                            }
                          }}
                        >
                          {r.thumb_url ? (
                            <img className="thumb" src={r.thumb_url} alt="" loading="lazy" />
                          ) : (
                            <div className="thumb-placeholder">
                              <MediaPlaceholderIcon r={r} />
                            </div>
                          )}
                          <div className="review-info">
                            <div className="row-title">{r.work_order_title || r.title}</div>
                            {r.questions[0]?.q && (
                              <div className="row-preview muted">Q1: {r.questions[0].q}</div>
                            )}
                            <div className="row-meta">
                              {r.work_order && <span className="pill mono"><OrderLink wo={r.work_order} project={r.project_slug} /></span>}
                              <span className="pill">{deptName(r.dept)}</span>
                              {r.agent && <span className="pill">{r.agent}</span>}
                              {r.active_claim && <CheckoutTag claim={r.active_claim} />}
                              <span>{r.question_count} question{r.question_count === 1 ? '' : 's'}</span>
                              <span>· {r.media_count} file{r.media_count === 1 ? '' : 's'}</span>
                              <span>· {formatRelativeTime(r.created_at)}</span>
                            </div>
                          </div>
                          <div className="row-actions" onClick={(e) => e.stopPropagation()}>
                            {r.media_count > 0 && (
                              <button
                                className="btn sm share-btn"
                                onClick={() => shareReviewToCommunity(r.id)}
                                title="Post this review's pictures and clips to the Community Hub"
                              >
                                <Users size={12} /> Share
                              </button>
                            )}
                            <button className="btn sm" onClick={() => openReview(r.id)}>
                              Open Review <ArrowRight size={12} />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </>
                )}

                {otherRows.length > 0 && (
                  <>
                    <div className="section-head">
                      <CircleHelp size={15} color="var(--amber)" />
                      <h2>Also Waiting</h2>
                      <span className="subcount mono">{otherRows.length}</span>
                    </div>
                    <div className="queue">
                      {otherRows.map((d) => (
                        <NeedsYouRow key={d.id} reviews={reviews}
                          item={d}
                          onOpenReview={(rid) => openReview(rid)} onAnswered={(msg) => refreshAll(msg)} />
                      ))}
                    </div>
                  </>
                )}

                {/* Older decision / proposal items stored before everything became a review */}
                {legacyDecisions.length > 0 && (
                  <>
                    <div className="section-head">
                      <CircleHelp size={15} color="var(--amber)" />
                      <h2>Older Questions</h2>
                      <span className="subcount mono">{legacyDecisions.length}</span>
                    </div>
                    <div className="queue">
                      {legacyDecisions.map((d) => (
                        <QuickDecisionCard
                          key={d.id}
                          item={d}
                          onAnswered={(msg) => refreshAll(msg)}
                          onOpenReview={(rid) => openReview(rid)}
                        />
                      ))}
                    </div>
                  </>
                )}

                {producerAlerts.length > 0 && (
                  <details style={{ marginBlock: 20 }}>
                    <summary style={{ cursor: 'pointer' }}>
                      Producer follow-ups ({producerAlerts.length}) · No response needed
                    </summary>
                    <p className="muted">The producer checks delays, blocked work and failed tests here. You can inspect an alert or leave a note.</p>
                    <div className="queue">
                      {producerAlerts.map(d => (
                        <NeedsYouRow key={d.id} reviews={reviews}
                          item={{ ...d, review_id: stuckReviewId(d, reviews) }}
                          onOpenReview={rid => openReview(rid)} onAnswered={msg => refreshAll(msg)} />
                      ))}
                    </div>
                  </details>
                )}

                {/* Department Overview */}
                <div className="section-head">
                  <Columns2 size={15} className="muted" />
                  <h2>Department Overview</h2>
                  <button className="right" onClick={() => setView('board')}>
                    Open Roadmap & Board <ChevronRight size={13} />
                  </button>
                </div>
                <div className="overview" style={{ marginBottom: 24 }}>
                  {departments.map((d) => (
                    <button
                      className="dept-card"
                      key={d.id}
                      onClick={() => {
                        resetLibrary({ department: d.id })
                        setView('reviews')
                      }}
                    >
                      <div className="dept-top">
                        <span>{d.name}</span>
                        <ChevronRight size={14} className="muted" />
                      </div>
                      <div className="dept-stats">
                        <span><b className="mono">{d.review_count}</b>Reviews</span>
                        <span>
                          <b className={`mono ${d.waiting_reviews || d.board?.waiting ? 'warn' : ''}`}>
                            {d.waiting_reviews || d.board?.waiting || 0}
                          </b>
                          Waiting
                        </span>
                        {d.board?.open !== undefined && (
                          <span><b className="mono">{d.board.open}</b>Open</span>
                        )}
                        {d.board?.done !== undefined && (
                          <span><b className="mono">{d.board.done}</b>Done</span>
                        )}
                      </div>
                    </button>
                  ))}
                </div>

                {/* Recently Submitted (includes feedback, decisions, redlines & tickets!) */}
                {(overview?.recent_submissions.length || 0) > 0 && (
                  <div>
                    <button className="btn ghost sm" onClick={() => setShowRecent((s) => !s)} style={{ marginBottom: 10 }}>
                      <Clock3 size={13} /> Recently Submitted ({overview?.recent_submissions.length})
                      <ChevronDown size={13} style={{ transform: showRecent ? 'rotate(180deg)' : undefined }} />
                    </button>
                    {showRecent && (
                      <div className="queue">
                        {overview?.recent_submissions.slice(0, 12).map((s) => (
                          <div className="queue-row" key={`${s.kind}-${s.id}`}>
                            <div style={{ minWidth: 0, flex: 1 }}>
                              <div className="row-title">{s.title}</div>
                              <div className="row-meta">
                                <span
                                  className={`pill ${
                                    s.collected_at
                                      ? 'green'
                                      : s.advisory && !s.forwarded_at
                                        ? 'amber'
                                        : 'blue'
                                  }`}
                                >
                                  {s.collected_at
                                    ? `Picked up by ${s.collected_by || 'agent'}`
                                    : s.advisory && !s.forwarded_at
                                      ? `${s.kind === 'ticket' ? 'Friend idea' : 'Friend feedback'} (${s.author_name || 'Guest'})`
                                      : 'Waiting for agent'}
                                </span>
                                <span>{formatStatusLabel(s.decision)}</span>
                                {s.author_name && (!s.advisory || s.forwarded_at) && <span>· {s.author_name}</span>}
                                <span>· {formatRelativeTime(s.created_at)}</span>
                              </div>
                            </div>
                            {s.review_id ? (
                              <button className="btn ghost sm" onClick={() => openReview(s.review_id)}>
                                View <ArrowRight size={12} />
                              </button>
                            ) : s.kind === 'ticket' ? (
                              <button className="btn ghost sm" onClick={() => navigateView('tickets')}>
                                Triage <ArrowRight size={12} />
                              </button>
                            ) : null}
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </>
            )}

            {/* VIEW 2: ALL REVIEWS */}
            {view === 'reviews' && (
              <>
                <div className="page-title">
                  <div>
                    <div className="eyebrow">{projectName} / LIBRARY</div>
                    <h1>{deptFilter ? `${deptName(deptFilter)} Reviews` : 'All Reviews'}</h1>
                    <p className="subtitle">
                      {mode === 'orders'
                        ? 'Expand a work order for its reviews. The badge shows the latest matching review.'
                        : mode === 'individual' ? 'One entry per submission, including earlier rounds.'
                        : 'Reviews with no WO number or an older department reference.'}
                    </p>
                  </div>
                  {isActiveProjectTeam && canManageAccess && (
                    <button className="btn sm" onClick={() => navigateView('admin', true)}>
                      <KeyRound size={13} /> Agent setup
                    </button>
                  )}
                </div>

                {homeView === 'reviews' && projectSlug !== 'all' && !deptFilter && (
                  <CatchupStrip
                    key={projectSlug}
                    projectSlug={projectSlug}
                    onOpenReview={(id) => openReview(id)}
                    onOpenView={(v) => navigateView(v)}
                  />
                )}

                {auth.user?.id && <RecentlyViewed user={auth.user.id} reviews={reviews} open={openReview} />}
                <div className="filters">
                  <input
                    placeholder="Filter title, WO, agent, @username…"
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                  {auth.user?.id && <button className={'btn sm' + (savedReviews ? ' selected' : '')}
                    aria-pressed={savedReviews} onClick={() => change({ savedReviews: !savedReviews })}>
                    <Bookmark size={13} /> Saved reviews
                  </button>}
                  {[
                    ['all', 'All'],
                    ['needs_review', 'Needs Review'],
                    ['pow_wow', 'Pow Wow'],
                    ['changes_requested', 'Changes'],
                    ['answered', 'Answered'],
                    ['approved', 'Approved'],
                    ['superseded', 'Superseded'],
                  ].map(([k, lbl]) => (
                    <button
                      key={k}
                      className={`btn sm ${statusFilter === k ? 'selected' : ''}`}
                      onClick={() => change({ statusFilter: k })}
                    >
                      {lbl}
                    </button>
                  ))}
                  <select aria-label="Department filter" value={deptFilter} onChange={(e) => { setRouteDept(''); change({ department: e.target.value }) }} style={{ height: 32, fontSize: 12 }}>
                    <option value="">All departments</option>
                    {departments.map((d) => (
                      <option key={d.id} value={d.id}>{d.name}</option>
                    ))}
                  </select>
                  {isActiveProjectTeam && (
                    <select aria-label="Checked out by" title="Checked out by" value={holderFilter}
                      onChange={(e) => change({ holderFilter: e.target.value })} style={{ height: 32, fontSize: 12, maxWidth: '100%' }}>
                      <option value="">Checked out by: All</option>
                      <option value="mine">My checkouts</option>
                      <option value="held">All checked out</option>
                      <option value="free">Not checked out</option>
                      {holders.map(([id, label]) => <option key={id} value={id}>{label}</option>)}
                    </select>
                  )}
                  {agents.length > 0 && (
                    <select aria-label="Agent filter" value={agentFilter} onChange={(e) => change({ agentFilter: e.target.value })} style={{ height: 32, fontSize: 12 }}>
                      <option value="">All agents</option>
                      {agents.map((a) => (
                        <option key={a} value={a}>{a}</option>
                      ))}
                    </select>
                  )}
                  <select
                    aria-label="Sort reviews"
                    value={sortBy}
                    onChange={(e) => change({ sortBy: e.target.value as SortId })}
                    style={{ height: 32, fontSize: 12 }}
                  >
                    <option value="newest">Sort: Newest</option>
                    <option value="attention">Sort: Needs attention</option>
                    <option value="updated">Sort: Recently updated</option>
                    <option value="work_order">Sort: Work Order</option>
                    <option value="redlines">Sort: Most redlines</option>
                    {isActiveProjectTeam && <option value="holder">Sort: Checked out by</option>}
                  </select>
                  {statusFilter === 'all' && (
                    <button
                      className={`btn sm ${hideSuperseded ? 'selected' : ''}`}
                      onClick={() => change({ hideSuperseded: !hideSuperseded })}
                      title="Hide superseded earlier rounds"
                    >
                      {hideSuperseded ? 'Hiding superseded' : 'Hide superseded'}
                    </button>
                  )}
                  <div className="seg-group" role="group" aria-label="Layout">
                    <button
                      className={`btn sm ${libraryLayout === 'cards' ? 'selected' : ''}`}
                      onClick={() => change({ libraryLayout: 'cards' })}
                      title="Expandable cards"
                    >
                      <Layers size={13} />
                    </button>
                    <button
                      className={`btn sm ${libraryLayout === 'grid' ? 'selected' : ''}`}
                      onClick={() => change({ libraryLayout: 'grid' })}
                      title="Gallery grid"
                    >
                      <Grid2X2 size={13} />
                    </button>
                    <button
                      className={`btn sm ${libraryLayout === 'list' ? 'selected' : ''}`}
                      onClick={() => change({ libraryLayout: 'list' })}
                      title="Compact list"
                    >
                      <List size={13} />
                    </button>
                  </div>
                  <button className="btn sm ghost" onClick={() => resetLibrary()}>Reset filters</button>
                </div>

                <div className="checkout-filters review-modes" role="group" aria-label="Group reviews">
                  {([['orders', 'Work orders'], ['individual', 'Individual reviews'], ['unlinked', 'Without a WO']] as const).map(([id, name]) => (
                    <button key={id} aria-pressed={mode === id} disabled={id === 'orders' && !reviews.some(orderId)}
                      onClick={() => change({ reviewMode: id })}>
                      {name} <b>{reviewGroups[id].length}</b>
                    </button>
                  ))}
                </div>

                {libraryLayout === 'cards' ? (
                  <div className="review-orders">
                    {displayCards.map(group => (
                      <ReviewOrderCard key={mode + ':' + group.lead.id} group={group} open={openReview}
                        grouped={mode === 'orders'} deptName={deptName} team={isActiveProjectTeam}
                        allGames={projectSlug === 'all'}
                        checkout={<ReviewCheckout review={group.lead} userId={auth.user?.id} refresh={refreshAll} showTag={false} />} />
                    ))}
                  </div>
                ) : libraryLayout === 'list' ? (
                  <div className="panel" style={{ overflowX: 'auto' }}>
                    <table className="table">
                      <thead>
                        <tr>
                          <th>WO</th>
                          <th>Title</th>
                          <th>Status</th>
                          <th>Dept</th>
                          <th>Agent</th>
                          {isActiveProjectTeam && <th>Checkout</th>}
                          <th className="num">Media / Qs / RL</th>
                          <th className="num">Created</th>
                        </tr>
                      </thead>
                      <tbody>
                        {displayCards.map(({ lead, rounds }) => (
                          <tr key={lead.id} className="clickable" onClick={() => openReview(lead.id)}>
                            <td className="mono">{lead.work_order ? <OrderLink wo={lead.work_order} project={lead.project_slug} /> : '—'}</td>
                            <td>
                              <strong>{lead.work_order_title || lead.title}</strong>
                              {lead.round_label && <div className="muted">{lead.round_label}</div>}
                          {lead.waiting_on && <span className="pill amber">Waiting on @{lead.waiting_on}</span>}
                          {lead.answered_by_name && <div className="muted">Answered by {lead.answered_by_name}</div>}
                              {rounds.length > 1 && (
                                <span className="pill blue" style={{ marginLeft: 7 }}>{rounds.length} rounds</span>
                              )}
                            </td>
                            <td>
                              <span className={`pill ${statusPillClass(lead.status)}`}>{formatStatusLabel(lead.status)}</span>
                            </td>
                            <td className="muted">{deptName(lead.dept)}</td>
                            <td className="muted">{lead.agent || '—'}</td>
                            {isActiveProjectTeam && (
                              <td><ReviewCheckout review={lead} userId={auth.user?.id} refresh={refreshAll} /></td>
                            )}
                            <td className="num mono muted">
                              {lead.media_count}f · {lead.question_count}q · {lead.redline_count}rl
                            </td>
                            <td className="num muted"><Timestamp iso={lead.created_at} /></td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : (
                  <div className="gallery">
                    {displayCards.map(({ lead, rounds }) => (
                      <div className="gallery-card" key={lead.id} onClick={() => openReview(lead.id)}>
                        <div className="gallery-thumb">
                          {lead.thumb_url ? (
                            lead.thumb_kind === 'video' && !lead.thumb_url.includes('/thumb') ? (
                              <video src={lead.thumb_url} muted preload="metadata" />
                            ) : (
                              <img src={lead.thumb_url} alt="" loading="lazy" />
                            )
                          ) : (
                            <div className="empty-thumb">
                              <MediaPlaceholderIcon r={lead} />
                            </div>
                          )}
                        </div>
                        <div className="gallery-copy">
                          <div className="row-meta">
                            {lead.work_order && <span className="pill mono"><OrderLink wo={lead.work_order} project={lead.project_slug} /></span>}
                            <span className={`pill ${statusPillClass(lead.status)}`}>{formatStatusLabel(lead.status)}</span>
                            <span className="pill">{deptName(lead.dept)}</span>
                            {rounds.length > 1 && <span className="pill blue">{rounds.length} rounds</span>}
                          </div>
                          <h3>{lead.work_order_title || lead.title}</h3>
                          {lead.round_label && <div className="muted">{lead.round_label}</div>}
                          {lead.waiting_on && <span className="pill amber">Waiting on @{lead.waiting_on}</span>}
                          {lead.answered_by_name && <div className="muted">Answered by {lead.answered_by_name}</div>}
                          {lead.note && <div className="gallery-note">{lead.note}</div>}
                          <div className="row-meta">
                            {lead.agent && <span>{lead.agent} ·</span>}
                            <span>{lead.media_count} file{lead.media_count === 1 ? '' : 's'}</span>
                            {lead.question_count > 0 && <span>· {lead.question_count} Qs</span>}
                            {lead.redline_count > 0 && <span>· {lead.redline_count} redlines</span>}
                            <span style={{ marginLeft: 'auto' }}><Timestamp iso={lead.created_at} /></span>
                          </div>
                          <ReviewCheckout review={lead} userId={auth.user?.id} refresh={refreshAll} />
                          {rounds.length > 1 && (
                            <div className="thread-rounds-strip" onClick={(e) => e.stopPropagation()}>
                              {rounds.slice(0, 5).map((rd, idx) => (
                                <button
                                  key={rd.id}
                                  className={`btn ghost sm mono ${idx === 0 ? 'primary' : ''}`}
                                  onClick={() => openReview(rd.id)}
                                  title={rd.title}
                                >
                                  {rd.round_label || `v${rounds.length - idx}`}
                                </button>
                              ))}
                              {rounds.length > 5 && <span className="muted" style={{ fontSize: 11 }}>+{rounds.length - 5}</span>}
                            </div>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {displayCards.length === 0 && (
                  <div className="panel" style={{ padding: 36, textAlign: 'center', marginTop: 14 }}>
                    <AlertTriangle size={20} className="muted" style={{ marginBottom: 8 }} />
                    <div>No reviews match your current filters.</div>
                  </div>
                )}
              </>
            )}

            {view === 'team' && projectSlug && (
              projectSlug === 'all' ? <div className="page-title"><h1>Select a game to see checkouts</h1></div> :
              <TeamView key={projectSlug} queue={shortcut === 'queue'} clearShortcut={() => setShortcut(undefined)} deptName={deptName} project={projectSlug} refresh={boardRefreshKey} open={openReview} />
            )}

            {view === 'setup' && canViewSetup && projectSlug && <GameSetup producersFirst={startWithKeys} key={projectSlug} project={projectSlug}
              name={projectName} reload={loadProjects} openKeys={() => navigateView('admin', true)}
              openActivity={() => navigateView('activity')} />}

            {(view === 'production' || view === 'board' || view === 'documents') && projectSlug && isActiveProjectTeam && (singleGame || projectSlug === 'all') && (
              <PlanningWorkspace key={projectSlug} reviews={reviews} focus={focus} clearFocus={() => setFocus(undefined)} shortcut={shortcut} clearShortcut={() => setShortcut(undefined)} project={projectSlug} open={openReview} isDirector={gameOwner}
                requestIds={approvals.filter(r => r.project_slug === projectSlug).map(r => r.id).join(',')}
                onDecision={() => setNotifRefreshKey(n => n + 1)}
                view={view} refresh={boardRefreshKey} navigate={(target, order) => {
                  navigateView(target)
                  setFocus(order)
                }}>
                <BoardView
                  projectSlug={projectSlug}
                  refreshKey={boardRefreshKey}
                  onOpenDept={(depId) => {
                    resetLibrary({ department: depId })
                    setView('reviews')
                  }}
                  onOpenReview={(rid) => openReview(rid)}
                  onNewTicket={() => setTicketModalCtx({ open: true })}
                />
              </PlanningWorkspace>
            )}

            {/* VIEW 4: TICKETS & FRIEND IDEAS (human assignment and triage) */}
            {view === 'tickets' && (
              <>
                <div className="page-title">
                  <div>
                    <div className="eyebrow">{projectName} / {isActiveProjectOwner ? 'TRIAGE & TICKETS' : 'MY IDEAS'}</div>
                    <h1>{isActiveProjectOwner ? 'Tickets & Friend Ideas' : 'Ideas & submissions'}</h1>
                    <p className="subtitle">
                      {isActiveProjectOwner
                        ? 'Review each report and assign it to a person or their producer. Tickets stay here until you choose a recipient.'
                        : 'A human lead or game owner reviews reports and assigns the work.'}
                    </p>
                  </div>
                  {canSubmitTicketOnActiveProject && (
                    <button className="btn primary" onClick={() => setTicketModalCtx({ open: true })}>
                      <Plus size={14} /> {isActiveProjectOwner ? 'New Ticket' : 'Suggest Idea'}
                    </button>
                  )}
                </div>

                {auth.user?.id && <IdeaVotes key={projectSlug} project={projectSlug} refreshKey={boardRefreshKey} target={idea}
                  tickets={tickets} showTicket={id => {
                    setTicketAreaFilter('')
                    setTicketPriorityFilter('all')
                    setTicketStatusFilter('all')
                    setTicketSearch(id)
                    requestAnimationFrame(() => document.getElementById('ticket-' + id)?.scrollIntoView({block:'center'}))
                  }}/>}
                {tickets.length > 0 && (
                  <div className="filters">
                    <input
                      placeholder="Filter tickets or author…"
                      value={ticketSearch}
                      onChange={(e) => setTicketSearch(e.target.value)}
                    />
                    {['all', 'inbox', 'collected', 'filed'].map((st) => (
                      <button
                        key={st}
                        className={`btn sm ${ticketStatusFilter === st ? 'selected' : ''}`}
                        onClick={() => setTicketStatusFilter(st)}
                      >
                        {st === 'all' ? 'All statuses' : st}
                      </button>
                    ))}
                    <select
                      aria-label="Filter tickets by priority"
                      value={ticketPriorityFilter}
                      onChange={(e) => setTicketPriorityFilter(e.target.value)}
                      style={{ height: 32, fontSize: 12 }}
                    >
                      <option value="all">All priorities</option>
                      <option value="now">now</option>
                      <option value="soon">soon</option>
                      <option value="later">later</option>
                    </select>
                    <select
                      aria-label="Filter tickets by area"
                      value={ticketAreaFilter}
                      onChange={(e) => setTicketAreaFilter(e.target.value)}
                      style={{ height: 32, fontSize: 12 }}
                    >
                      <option value="">All areas</option>
                      {departments.map((d) => (
                        <option key={d.id} value={d.id}>{d.name}</option>
                      ))}
                      <option value="unsure">unsure</option>
                      <option value="kit">kit</option>
                    </select>
                  </div>
                )}

                <div className="panel" style={{ overflowX: 'auto' }}>
                  {filteredTickets.length === 0 ? (
                    <div style={{ padding: 40, textAlign: 'center' }}>
                      <ClipboardList size={24} className="muted" style={{ marginBottom: 8 }} />
                      <div style={{ fontWeight: 600 }}>
                        {tickets.length === 0 ? (isActiveProjectOwner ? 'No tickets yet' : 'You haven’t submitted any ideas yet') : 'No tickets match your filters'}
                      </div>
                      <p className="subtitle" style={{ marginTop: 4 }}>
                        {isActiveProjectOwner
                          ? 'Create a ticket or invite the team to submit ideas.'
                          : 'Click + Suggest Idea to drop an idea or bug report into this game’s triage queue.'}
                      </p>
                    </div>
                  ) : (
                    <table className="table">
                      <thead>
                        <tr>
                          <th>Ticket</th>
                          <th>Title &amp; Details</th>
                          <th>From</th>
                          <th>Type</th>
                          <th>Area</th>
                          <th>Priority</th>
                          {isActiveProjectOwner && <th>Milestone</th>}
                          <th>Status / Agent</th>
                          <th>Filed As</th>
                          <th></th>
                        </tr>
                      </thead>
                      <tbody>
                        {filteredTickets.map((t) => {
                          const canDelete =
                            isActiveProjectOwner ||
                            (Boolean(t.advisory) && !t.forwarded_at && !t.collected_at && t.author_user_id === auth.user?.id)
                          return (
                            <tr key={t.id} id={'ticket-' + t.id}>
                              <td className="mono">{t.id}</td>
                              <td>
                                <strong>{t.title}</strong>
                                {t.details && (
                                  <div className="muted" style={{ fontSize: 11.5, marginTop: 3, whiteSpace: 'pre-wrap' }}>
                                    {t.details}
                                  </div>
                                )}
                                <div className="row-meta" style={{ marginTop: 5 }}>
                                  {t.review_id && (
                                    <button
                                      className="btn ghost sm"
                                      style={{ paddingLeft: 0 }}
                                      onClick={() => openReview(t.review_id)}
                                    >
                                      Review: {t.review_id} <ArrowRight size={11} />
                                    </button>
                                  )}
                                  {t.media_filename && <span className="pill mono">{t.media_filename}</span>}
                                  {t.attachment_url && (
                                    <button
                                      className="btn ghost sm"
                                      onClick={() => setPreviewTicketShot(t.attachment_url!)}
                                    >
                                      <ImageIcon size={12} /> Screenshot
                                    </button>
                                  )}
                                  <Timestamp iso={t.created_at} />
                                </div>
                                <ReplyThread
                                  targetType="ticket"
                                  targetId={t.id}
                                  replies={t.replies ?? []}
                                  canReply={(auth.kind === 'owner' || auth.kind === 'friend') && canCommentPerm(activePerm)}
                                  isOwner={isActiveProjectOwner}
                                  currentUserId={auth.user?.id ?? null}
                                  onChanged={(msg) => refreshAll(msg)}
                                />
                              </td>
                              <td>
                                {t.advisory ? (
                                  <span className="pill amber" title="Ticket submitter">
                                    {t.author_name || 'Unknown submitter'}
                                  </span>
                                ) : (
                                  <span className="muted" style={{ fontSize: 11.5 }}>
                                    {t.author_name || 'Unknown submitter'}
                                  </span>
                                )}
                              </td>
                              <td><span className="pill">{t.type}</span></td>
                              <td>{t.area}</td>
                              <td>
                                {isActiveProjectOwner ? (
                                  <select
                                    aria-label="Ticket priority"
                                    className={`inline-select ${t.priority === 'now' ? 'red' : ''}`}
                                    value={t.priority}
                                    onChange={async (e) => {
                                      try {
                                        await api.updateTicket(t.id, { priority: e.target.value })
                                        refreshAll('Updated ticket priority')
                                      } catch (ex) {
                                        flash(errorMessage(ex, 'Could not update priority.'))
                                      }
                                    }}
                                  >
                                    <option value="now">now</option>
                                    <option value="soon">soon</option>
                                    <option value="later">later</option>
                                  </select>
                                ) : (
                                  <span className={`pill ${t.priority === 'now' ? 'red' : ''}`}>{t.priority}</span>
                                )}
                              </td>
                              {isActiveProjectOwner && <td className="mono">{t.milestone}</td>}
                              <td>
                                <TicketAssignment ticket={t} onAssigned={refreshAll} />
                                {isActiveProjectOwner ? (
                                  <select
                                    aria-label="Ticket status"
                                    className={`inline-select ${statusPillClass(t.status)}`}
                                    value={t.status}
                                    onChange={async (e) => {
                                      try {
                                        await api.updateTicket(t.id, { status: e.target.value })
                                        refreshAll('Updated ticket status')
                                      } catch (ex) {
                                        flash(errorMessage(ex, 'Could not update status.'))
                                      }
                                    }}
                                  >
                                    <option value="inbox">inbox</option>
                                    <option value="collected">collected</option>
                                    <option value="filed">filed</option>
                                  </select>
                                ) : (
                                  <span className={`pill ${statusPillClass(t.status)}`}>
                                    {t.status}
                                  </span>
                                )}
                              </td>
                              <td className="mono">{t.filed_as || '—'}</td>
                              <td style={{ textAlign: 'right' }}>
                                {canDelete && (
                                  <button
                                    className="btn ghost sm"
                                    title="Delete ticket"
                                    onClick={async () => {
                                      if (!window.confirm(`Delete ticket ${t.id}?`)) return
                                      try {
                                        await api.deleteTicket(t.id)
                                        refreshAll('Ticket deleted')
                                      } catch (ex) {
                                        flash(errorMessage(ex, 'Could not delete ticket.'))
                                      }
                                    }}
                                  >
                                    <Trash2 size={13} />
                                  </button>
                                )}
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  )}
                </div>
              </>
            )}
            {/* VIEW 5: ADMIN & CREATOR ACCESS / MY GAMES / KEYS */}
            {view === 'admin' && canManageAccess && (
              <AdminView
                connectProducer={() => navigateView('setup', true)}
                openKeys={startWithKeys}
                initialProject={projectSlug}
                auth={auth}
                projects={projects}
                reviews={reviews}
                onFlash={(msg) => flash(msg)}
                onProjectsChanged={async (selectSlug) => {
                  await loadProjects()
                  if (selectSlug) {
                    setProjectSlug(selectSlug)
                    setView('overview')
                  }
                }}
              />
            )}
          </div>
        )}
      </main>

      {isActiveProjectOwner && (
        <CommandPalette
          open={paletteOpen}
          onClose={() => setPaletteOpen(false)}
          reviews={reviews}
          departments={departments}
          tickets={tickets}
          waitingCount={waitingReviews.length}
          onOpenReview={(id) => openReview(id, false)}
          onOpenDept={(depId) => {
            resetLibrary({ department: depId })
            setSelectedReviewId(null)
            setView('reviews')
          }}
          onNavigate={navigateView}
          onStartTriage={() => waitingReviews[0] && openReview(waitingReviews[0].id, true)}
          onNewTicket={() => setTicketModalCtx({ open: true })}
        />
      )}

      <CommunityComposer
        open={composer.open}
        seed={composer.seed}
        myGames={ownedProjects.map((p) => p.name)}
        onClose={() => setComposer({ open: false })}
        onPosted={(post) => {
          setComposer({ open: false })
          setCommunityRefreshKey((n) => n + 1)
          // Stay where you were (mid-review or in the viewer); the notice links to the hub
          flash(`Shared “${post.title}” to the Community Hub`, 'View →', () => {
            navigateView('community')
            setCommunityPostId(post.id)
          })
        }}
      />

      <DevicesModal
        open={devicesOpen}
        onClose={() => setDevicesOpen(false)}
        onSignedOutHere={() => {
          setDevicesOpen(false)
          handleLogout()
        }}
      />

      <PasswordModal
        open={passwordOpen || (Boolean(auth.user?.must_change_password) && !passwordLater)}
        required={Boolean(auth.user?.must_change_password)}
        username={auth.user?.username || ''}
        onClose={() => {
          setPasswordOpen(false)
          if (auth.user?.must_change_password) {
            // Re-read the account: if the password was changed the flag is gone; if "Later", ask again next visit.
            setPasswordLater(true)
            api.getMe().then(setAuth).catch(() => {})
          }
        }}
      />

      {canSubmitTicketOnActiveProject && (
        <TicketModal
          open={ticketModalCtx.open}
          projectSlug={projectSlug}
          projectName={projectName}
          projects={projects}
          departments={deptDefs}
          milestones={projectMilestones}
          defaultArea={selectedSummary?.dept || deptFilter || 'unsure'}
          linkedReviewId={selectedReviewId || ''}
          linkedReviewTitle={selectedSummary?.title || ''}
          linkedMediaFilename={ticketModalCtx.mediaFilename}
          initialDetailsPrefix={ticketModalCtx.detailsPrefix}
          isGuestShare={auth.kind === 'share'}
          onClose={() => setTicketModalCtx({ open: false })}
          onCreated={(isAdv) => refreshAll(isAdv ? 'Idea sent for human review' : 'Ticket saved for assignment')}
        />
      )}

      {previewTicketShot && (
        <div className="modal-backdrop" onClick={() => setPreviewTicketShot(null)}>
          <div className="studio" style={{ height: 'auto', maxHeight: '90vh' }} onClick={(e) => e.stopPropagation()}>
            <div className="studio-bar">
              <strong>Ticket Screenshot</strong>
              <button className="btn ghost sm" style={{ marginLeft: 'auto' }} onClick={() => setPreviewTicketShot(null)}>
                <X size={15} />
              </button>
            </div>
            <div style={{ padding: 14, textAlign: 'center', background: '#141517', overflow: 'auto' }}>
              <img src={previewTicketShot} alt="Ticket attachment" style={{ maxWidth: '100%', maxHeight: '76vh' }} />
            </div>
          </div>
        </div>
      )}

      {notice && (
        <div className="notice">
          <Check size={14} />
          <span>{notice.msg}</span>
          {notice.actionLabel && notice.onAction && (
            <button
              className="btn sm primary"
              style={{ marginLeft: 6 }}
              onClick={() => {
                notice.onAction?.()
                setNotice(null)
              }}
            >
              {notice.actionLabel}
            </button>
          )}
        </div>
      )}
    </div>
    </OrderNavigation.Provider>
  )
}
