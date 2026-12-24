import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react'
import {
  Box,
  ArrowDown,
  Bookmark,
  Pin,
  Search,
  Code2,
  Download,
  ExternalLink,
  FileText,
  Music,
  Film,
  Gamepad2,
  Image as ImageIcon,
  Link2,
  Maximize2,
  MessageSquare,
  Pencil,
  Play,
  Plus,
  Reply,
  Send,
  SmilePlus,
  Trash2,
  Upload,
  Users,
  X,
} from 'lucide-react'
import { api, formatBytes } from '../api'
import { useDraft } from '../useDraft'
import { Timestamp } from './Timestamp'
import type { AuthState, CommunityFeed, CommunityPost, CommunitySeed, HubReaction, ShareableMedia } from '../types'
import { copyTextToClipboard, errorMessage, safeHttpUrl } from '../utils'
import { MarkdownView } from './MarkdownView'
import { MentionField, MentionText, type ReplyEditor } from './Mentions'
import { loadModelViewer, TURNTABLE_RESUME_MS, TURNTABLE_SPEED } from '../modelViewer'

const KIND_FILTERS: [string, string][] = [
  ['', 'Everything'],
  ['image', 'Screens'],
  ['video', 'Videos'],
  ['demo', 'Playable demos'],
  ['audio', 'Audio'],
  ['model', '3D'],
  ['code', 'Code & docs'],
  ['link', 'Links'],
]

function coverOf(post: CommunityPost) {
  return post.files.find((f) => f.thumb_url) || null
}

function KindIcon({ kind, size = 30 }: { kind: string; size?: number }) {
  if (kind === 'demo') return <Gamepad2 size={size} />
  if (kind === 'audio') return <Music size={size} />
  if (kind === 'model' || kind === 'model3d') return <Box size={size} />
  if (kind === 'doc' || kind === 'markdown') return <FileText size={size} />
  if (kind === 'code') return <Code2 size={size} />
  if (kind === 'video') return <Film size={size} />
  if (kind === 'link') return <Link2 size={size} />
  return <ImageIcon size={size} />
}

/** Shows a shared markdown or code file (served as plain text). */
function TextFile({ url, filename, markdown }: { url: string; filename: string; markdown: boolean }) {
  const [text, setText] = useState<string | null>(null)
  useEffect(() => {
    let active = true
    setText(null)
    fetch(url, { credentials: 'same-origin' })
      .then((r) => (r.ok ? r.text() : Promise.reject(new Error(String(r.status)))))
      .then((t) => {
        if (!active) return
        setText(t.length > 200_000 ? `${t.slice(0, 200_000)}\n…(truncated, open the file for the rest)` : t)
      })
      .catch(() => {
        if (active) setText('Could not load the file.')
      })
    return () => {
      active = false
    }
  }, [url])
  return (
    <div className="community-textfile">
      <div className="community-textfile-head">
        {markdown ? <FileText size={13} /> : <Code2 size={13} />}
        <span>{filename}</span>
        <a className="btn ghost sm" href={url} target="_blank" rel="noopener noreferrer" style={{ marginLeft: 'auto' }}>
          <ExternalLink size={12} /> Raw
        </a>
      </div>
      {text === null ? (
        <p className="muted" style={{ padding: 12, margin: 0 }}>Loading…</p>
      ) : markdown ? (
        <div style={{ padding: '4px 14px' }}>
          <MarkdownView text={text} />
        </div>
      ) : (
        <pre className="code-block" style={{ margin: 0, borderRadius: 0 }}>{text}</pre>
      )}
    </div>
  )
}

export function CommunityView({
  auth,
  game,
  setGame,
  currentGame,
  openId,
  commentId,
  setOpenId,
  refreshKey,
  onCompose,
  onFlash,
}: {
  auth: AuthState
  game: string
  currentGame: string
  setGame: (value: string) => void
  openId: string | null
  commentId: number | null
  setOpenId: (id: string | null) => void
  refreshKey: number
  onCompose: () => void
  onFlash: (msg: string) => void
}) {
  const [kind, setKind] = useState('')
  const [query, setQuery] = useState('')
  const [q, setQ] = useState('')
  const [saved, setSaved] = useState(false)
  useEffect(() => {
    const timer = setTimeout(() => setQ(query.trim()), 200)
    return () => clearTimeout(timer)
  }, [query])
  const [author, setAuthor] = useState('')
  const mine = !!author && author === auth.user?.username
  const copyFeed = async () => {
    const qs = new URLSearchParams({ view: 'community' })
    if (game) qs.set('game', game)
    const copied = await copyTextToClipboard(window.location.origin + '/?' + qs)
    onFlash(copied ? 'Feed link copied' : 'Copy failed. Use the address bar to copy the feed link.')
  }
  const [feed, setFeed] = useState<CommunityFeed | null>(null)
  const [more, setMore] = useState<CommunityPost[]>([])
  const [loadingMore, setLoadingMore] = useState(false)
  const [err, setErr] = useState('')
  const loadSeqRef = useRef(0)

  const load = useCallback(async () => {
    const seq = ++loadSeqRef.current
    setLoadingMore(false)
    try {
      const res = await api.listCommunity({ kind, author, game, q, saved })
      if (seq !== loadSeqRef.current) return
      setFeed(res)
      setMore([])
      setErr('')
    } catch (ex) {
      if (seq !== loadSeqRef.current) return
      setErr(errorMessage(ex, 'Could not load the Community Hub.'))
    }
  }, [kind, author, game, q, saved])

  useEffect(() => {
    load()
  }, [load, refreshKey])

  const posts = [...(feed?.posts || []), ...more]
  const games = Array.from(new Set([game, currentGame, ...(feed?.games || [])].filter(Boolean)))
  const filtered = query.trim() || saved || kind || author
  const clear = () => { setQuery(''); setQ(''); setSaved(false); setKind(''); setAuthor('') }
  const bookmarkChanged = (id: string, bookmarked: boolean) => {
    const update = (items: CommunityPost[]) => items.map(item => item.id === id ? {...item, bookmarked} : item)
      .filter(item => !saved || item.bookmarked)
    setFeed(f => f && { ...f, posts: update(f.posts) })
    setMore(update)
  }
  const loadMore = async () => {
    if (loadingMore) return
    const last = posts[posts.length - 1]
    const cursor = feed?.next_cursor || last?.created_at
    if (!cursor) return
    const seq = loadSeqRef.current
    setLoadingMore(true)
    setErr('')
    try {
      const res = await api.listCommunity({ kind, author, game, q, saved, before: cursor })
      if (seq !== loadSeqRef.current) return
      setMore((m) => [...m, ...res.posts])
      setFeed((f) => (f ? { ...f, has_more: res.has_more, next_cursor: res.next_cursor } : f))
    } catch (ex) {
      if (seq !== loadSeqRef.current) return
      setErr(errorMessage(ex, 'Could not load older posts.'))
    } finally {
      if (seq === loadSeqRef.current) setLoadingMore(false)
    }
  }

  return (
    <>
      <div className="page-title">
        <div>
          <div className="eyebrow">WORKSPACE / COMMUNITY</div>
          <h1>Community Hub</h1>
          <p className="subtitle">
            {game ? 'Posts for ' + game + ' · Visible to all Hub members' : 'Screens, clips and playable demos from across the studio.'}
          </p>
        </div>
        <button className="btn primary" onClick={onCompose}>
          <Plus size={14} /> Share something
        </button>
      </div>

      <div className="hub-filterbar">
        <label className="hub-search">
          <Search size={16} />
          <input type="search" placeholder="Search title, game or author" aria-label="Search Community Hub"
            value={query} onChange={e => setQuery(e.target.value)} />
        </label>
        <select aria-label="Game feed" value={game} onChange={e => setGame(e.target.value)}>
          <option value="">All games</option>
          {games.map(g => <option key={g} value={g}>{g}</option>)}
        </select>
        <button className={'btn' + (saved ? ' selected' : '')} aria-pressed={saved} onClick={() => setSaved(!saved)}>
          <Bookmark size={14} fill={saved ? 'currentColor' : 'none'} /> Saved posts
        </button>
      </div>
      <div className="filters">
        {auth.user?.username && <button className={'btn sm' + (mine ? ' selected' : '')}
          aria-pressed={mine} onClick={() => setAuthor(mine ? '' : auth.user!.username)}>
          My posts
        </button>}
        <button className="btn sm" onClick={copyFeed} title="Share this game feed without personal filters">
          <Link2 size={13} /> Copy feed link
        </button>
        {KIND_FILTERS.map(([k, label]) => (
          <button key={k || 'all'} className={`btn sm ${kind === k ? 'selected' : ''}`} onClick={() => setKind(k)}>
            {label}
          </button>
        ))}
        {author && !mine && (
          <button className="btn sm selected" onClick={() => setAuthor('')} title="Show everyone">
            @{author} <X size={11} />
          </button>
        )}
        {feed && feed.my_quota_bytes !== null && (
          <span className="muted mono" style={{ marginLeft: 'auto', fontSize: 11 }}>
            Your space: {formatBytes(feed.my_used_bytes)} / {formatBytes(feed.my_quota_bytes)}
          </span>
        )}
      </div>

      {err && <div className="community-error">{err}</div>}

      {!feed ? (
        <p className="muted">Loading…</p>
      ) : posts.length === 0 ? (
        <div className="panel community-empty">
          <Users size={22} />
          <div>
            <strong>{filtered ? 'No matching posts' : 'Nothing here yet.'}</strong>
            <p className="muted" style={{ margin: '4px 0 0' }}>
              {saved ? 'Use the bookmark on a post to save it here.' : filtered ? 'Try a different title, game or author.'
                : 'Share a screenshot, a clip or a playable web build of your game.'}
            </p>
          </div>
          {filtered && <button className="btn sm" onClick={clear}>Clear filters</button>}
          {game && <button className="btn sm" onClick={() => setGame('')}>All games</button>}
        </div>
      ) : (
        <div className="community-grid">
          {posts.map((p) => {
            const cover = coverOf(p)
            const hasDemo = p.files.some((f) => f.kind === 'demo')
            return (
              <div key={p.id} className="community-card">
                <button type="button" className="community-card-open" onClick={() => setOpenId(p.id)}>
                  <div className="community-cover">
                    {cover ? (
                      <img src={cover.thumb_url} alt="" loading="lazy" />
                    ) : hasDemo ? (
                      <Gamepad2 size={34} />
                    ) : p.files[0] ? (
                      <div className="community-cover-file">
                        <KindIcon kind={p.files[0].kind} />
                        <span>{p.files[0].filename}</span>
                      </div>
                    ) : (
                      <KindIcon kind="link" />
                    )}
                    <div className="community-badges">
                      {p.kinds.includes('demo') && (
                        <span className="pill green">
                          <Play size={10} /> Playable
                        </span>
                      )}
                      {p.kinds.includes('video') && (
                        <span className="pill blue">
                          <Film size={10} /> Video
                        </span>
                      )}
                      {p.kinds.includes('audio') && <span className="pill">Audio</span>}
                      {p.kinds.includes('model') && <span className="pill">3D</span>}
                      {(p.kinds.includes('code') || p.kinds.includes('doc')) && <span className="pill">Code / doc</span>}
                      {p.files.length > 1 && <span className="pill">{p.files.length} files</span>}
                    </div>
                  </div>
                  <div className="community-card-title">
                    {p.pinned && <span className="hub-pinned"><Pin size={12}/> Pinned</span>}
                    <div className="row-title"><MentionText text={p.title} mentions={p.mentions} /></div>
                  </div>
                </button>
                <div className="community-card-body">
                  <div className="row-meta">
                    <button
                      type="button"
                      className="community-author"
                      onClick={() => {
                        if (p.author_username) setAuthor(p.author_username)
                      }}
                    >
                      {p.author_name}
                    </button>
                    {p.game && <button className="hub-game" title={'View ' + p.game + ' feed'}
                      onClick={() => setGame(p.game)}>{p.game}</button>}
                    <Timestamp iso={p.created_at} />
                    {p.reactions.length > 0 && (
                      <button type="button" className="hub-reaction-total" onClick={() => setOpenId(p.id)}
                        title="View reactions">
                        {p.reactions.map(r => r.emoji).join('')} {p.reactions.reduce((sum, r) => sum + r.count, 0)}
                      </button>
                    )}
                    {p.comment_count > 0 && (
                      <button className="btn ghost sm" title="Open comments" onClick={() => setOpenId(p.id)}>
                        <MessageSquare size={11} /> {p.comment_count}
                      </button>
                    )}
                    <SavePost post={p} onChange={bookmarkChanged} onError={setErr} />
                  </div>
                </div>
              </div>
            )
          })}
        </div>
      )}
      {feed?.has_more && (
        <div style={{ display: 'flex', justifyContent: 'center', marginTop: 16 }}>
          <button type="button" className="btn" onClick={loadMore} disabled={loadingMore}>
            {loadingMore ? 'Loading…' : 'Show older posts'}
          </button>
        </div>
      )}

      {openId && (
        <PostViewer
          key={openId}
          postId={openId}
          commentId={commentId}
          auth={auth}
          onBookmark={bookmarkChanged}
          refreshKey={refreshKey}
          onClose={() => setOpenId(null)}
          onChanged={load}
          onFlash={onFlash}
        />
      )}
    </>
  )
}

function DemoPlayer({ url, filename }: { url: string; filename: string }) {
  const [playing, setPlaying] = useState(false)
  const frame = useRef<HTMLIFrameElement>(null)
  if (!playing) {
    return (
      <div className="demo-start">
        <Gamepad2 size={30} />
        <div style={{ fontWeight: 600 }}>{filename}</div>
        <button className="btn primary" onClick={() => setPlaying(true)}>
          <Play size={14} /> Play demo
        </button>
        <span className="muted" style={{ fontSize: 11 }}>
          Runs in a sandbox. Click inside the game to give it the keyboard and mouse.
        </span>
      </div>
    )
  }
  return (
    <div className="demo-wrap">
      <iframe
        ref={frame}
        src={url}
        title={filename}
        sandbox="allow-scripts allow-pointer-lock allow-downloads"
        allow="fullscreen; gamepad; autoplay"
        allowFullScreen
      />
      <div className="demo-bar">
        <button
          type="button"
          className="btn sm"
          onClick={() => {
            frame.current?.requestFullscreen?.()?.catch(() => {})
          }}
        >
          <Maximize2 size={12} /> Fullscreen
        </button>
        <a className="btn sm" href={url} target="_blank" rel="noopener noreferrer">
          <ExternalLink size={12} /> Open in new tab
        </a>
        <button className="btn sm ghost" onClick={() => setPlaying(false)} style={{ marginLeft: 'auto' }}>
          Stop
        </button>
      </div>
    </div>
  )
}

const emojis = { '👍': 'Like', '❤️': 'Love', '😂': 'Laugh', '🎉': 'Celebrate', '😮': 'Wow' }

function PostActions({ reactions, onReact, onReply, username, busy, children }: {
  reactions: HubReaction[]
  onReact: (emoji: string | null) => void
  onReply: (name: string) => void
  username: string
  busy: boolean
  children?: React.ReactNode
}) {
  const [picking, setPicking] = useState(false)
  const trigger = useRef<HTMLButtonElement>(null)
  const mine = reactions.find(r => r.mine)?.emoji
  const react = (emoji: string) => {
    setPicking(false)
    onReact(emoji === mine ? null : emoji)
  }
  return (
    <div className="hub-actions">
      {reactions.map(r => (
        <button key={r.emoji} className="hub-chip" disabled={busy} aria-pressed={r.mine}
          title={r.mine ? 'Remove reaction' : 'React'} onClick={() => react(r.emoji)}>
          {r.emoji} <span>{r.count}</span>
        </button>
      ))}
      <div onBlur={e => { if (!e.currentTarget.contains(e.relatedTarget)) setPicking(false) }}
        onKeyDown={e => {
          if (picking && e.key === 'Escape') {
            e.stopPropagation()
            setPicking(false)
            trigger.current?.focus()
          }
        }}>
        <button className="btn ghost sm" ref={trigger} title="React" aria-label="React" aria-expanded={picking}
          disabled={busy} onClick={() => setPicking(!picking)}><SmilePlus size={16} /></button>
        {picking && <div className="hub-emoji-picker" role="group" aria-label="Choose a reaction">
          {Object.entries(emojis).map(([emoji, label]) => (
            <button key={emoji} title={label} aria-label={label} aria-pressed={mine === emoji}
              onClick={() => react(emoji)}>{emoji}</button>
          ))}
        </div>}
      </div>
      {username && <button className="btn ghost sm" disabled={busy} aria-label={`Reply to @${username}`}
        onClick={() => onReply(username)}><Reply size={14} /> Reply</button>}
      {children}
    </div>
  )
}

type BookmarkChange = (id: string, saved: boolean) => void

function SavePost({post, onChange, onError}: {
  post: CommunityPost; onChange: BookmarkChange; onError: (message: string) => void
}) {
  const [busy, setBusy] = useState(false)
  const label = post.bookmarked ? 'Remove post bookmark' : 'Save post'
  return <button type="button" className="btn ghost sm hub-save" aria-label={label} title={label}
    aria-pressed={post.bookmarked} disabled={busy} onClick={async () => {
      setBusy(true)
      try {
        const {enabled} = await api.setHubFlag(post.id, 'bookmark', !post.bookmarked)
        onChange(post.id, enabled)
      } catch (e) { onError(errorMessage(e, 'Could not save bookmark.')) }
      finally { setBusy(false) }
    }}>
    <Bookmark size={16} fill={post.bookmarked ? 'currentColor' : 'none'}/>
  </button>
}

function PostViewer({
  postId,
  commentId,
  onBookmark,
  auth,
  refreshKey,
  onClose,
  onChanged,
  onFlash,
}: {
  postId: string
  commentId: number | null
  onBookmark: BookmarkChange
  auth: AuthState
  refreshKey: number
  onClose: () => void
  onChanged: () => void
  onFlash: (msg: string) => void
}) {
  const [post, setPost] = useState<CommunityPost | null>(null)
  const [err, setErr] = useState('')
  const { text: comment, change: setComment, local } = useDraft(auth.user?.id, 'hub.' + postId)
  const newest = useRef<HTMLDivElement>(null)
  const target = useRef<HTMLDivElement | null>(null)
  const seenKey = auth.user?.id ? 'reviewstudio.comments.' + auth.user.id + '.' + postId : ''
  // Keep the marker from entry for this visit, even after a live refresh.
  const [lastVisit] = useState(() => {
    try {
      const stored = seenKey ? localStorage.getItem(seenKey) : null
      return stored === null ? null : Number(stored)
    } catch { return null }
  })
  const latestId = post?.comments?.at(-1)?.id ?? 0
  useEffect(() => {
    if (!post || !seenKey) return
    try {
      const previous = localStorage.getItem(seenKey)
      if (previous === null || latestId > Number(previous)) localStorage.setItem(seenKey, String(latestId))
    } catch { /* Continue without a visit marker when browser storage is unavailable. */ }
  }, [post, latestId, seenKey])
  const foundComment = post?.comments?.some(c => c.id === commentId)
  useLayoutEffect(() => {
    if (!commentId || !foundComment) return
    target.current?.focus({ preventScroll: true })
    target.current?.scrollIntoView({ block: 'center' })
  }, [commentId, foundComment])
  const composer = useRef<ReplyEditor>(null)
  const [edit, setEdit] = useState<{ id: number; original: string; text: string } | null>(null)
  const [copied, setCopied] = useState(false)
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState({ title: '', body: '', game: '', link_url: '' })
  const [busy, setBusy] = useState(false)
  const loadSeq = useRef(0)

  useEffect(() => {
    const seq = ++loadSeq.current
    api
      .getCommunityPost(postId)
      .then((r) => {
        if (seq === loadSeq.current) setPost(r.post)
      })
      .catch((ex) => {
        if (seq === loadSeq.current) setErr(errorMessage(ex, 'Could not load the post.'))
      })
    return () => {
      loadSeq.current++
    }
  }, [postId, refreshKey])

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape' || busy) return
      if (edit) setEdit(null)
      else if (editing) setEditing(false)
      else onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [busy, edit, editing, onClose])

  const replyTo = (username: string) => {
    setErr(composer.current?.replyTo(username) ? '' : 'Make room in your comment for the mention.')
  }

  const copyLink = async () => {
    const query = new URLSearchParams({ view: 'community', post: postId })
    const ok = await copyTextToClipboard(window.location.origin + '/?' + query)
    setCopied(ok)
    if (ok) window.setTimeout(() => setCopied(false), 2200)
    else setErr('Copy failed. You can copy the post link from the address bar.')
  }

  const togglePin = async () => {
    if (!post || busy) return
    setBusy(true)
    setErr('')
    try {
      const { enabled } = await api.setHubFlag(post.id, 'pin', !post.pinned)
      setPost(p => p && { ...p, pinned: enabled })
      onChanged()
    } catch (e) { setErr(errorMessage(e, 'Could not update pin.')) }
    finally { setBusy(false) }
  }

  const react = async (emoji: string | null, commentId?: number) => {
    if (busy) return
    setBusy(true)
    setErr('')
    try {
      const r = await api.reactToCommunity(postId, emoji, commentId)
      loadSeq.current++
      setPost(r.post)
      onChanged()
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not save your reaction.'))
    } finally {
      setBusy(false)
    }
  }

  const saveComment = async () => {
    if (!edit?.text.trim() || busy) return
    setBusy(true)
    setErr('')
    try {
      const r = await api.editCommunityComment(edit.id, edit.text, edit.original)
      loadSeq.current++
      setPost(r.post)
      setEdit(null)
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not save your comment.'))
    } finally {
      setBusy(false)
    }
  }

  const send = async () => {
    if (!comment.trim() || busy) return
    setBusy(true)
    setErr('')
    try {
      const r = await api.addCommunityComment(postId, comment)
      loadSeq.current++
      setPost(r.post)
      setComment('')
      onChanged()
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not post the comment.'))
    } finally {
      setBusy(false)
    }
  }

  const save = async () => {
    if (busy) return
    setBusy(true)
    setErr('')
    try {
      const r = await api.updateCommunityPost(postId, draft)
      loadSeq.current++
      setPost(r.post)
      setEditing(false)
      onChanged()
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not save.'))
    } finally {
      setBusy(false)
    }
  }

  const remove = async () => {
    if (busy || !post || !window.confirm(`Delete "${post.title}" and its files?`)) return
    setBusy(true)
    setErr('')
    try {
      await api.deleteCommunityPost(postId)
      onFlash('Post deleted')
      onChanged()
      onClose()
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not delete the post.'))
    } finally {
      setBusy(false)
    }
  }

  const removeComment = async (commentId: number) => {
    if (busy) return
    setBusy(true)
    setErr('')
    try {
      const r = await api.deleteCommunityComment(commentId)
      loadSeq.current++
      setPost(r.post)
      onChanged()
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not delete the comment.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose} role="dialog" aria-modal="true" aria-label="Community post">
      <div className="modal community-viewer" onClick={(e) => e.stopPropagation()}>
        <div className="modal-head">
          <span style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
            {post ? <MentionText text={post.title} mentions={post.mentions} /> : err ? 'Post unavailable' : 'Loading…'}
          </span>
          <span style={{ display: 'flex', gap: 6 }}>
            {post?.can_edit && !editing && (
              <>
                <button
                  className="btn ghost sm"
                  title="Edit"
                  onClick={() => {
                    setDraft({ title: post.title, body: post.body, game: post.game, link_url: post.link_url })
                    setEditing(true)
                  }}
                >
                  <Pencil size={13} />
                </button>
                <button className="btn ghost sm" title="Delete" onClick={remove}>
                  <Trash2 size={13} />
                </button>
              </>
            )}
            <button className="btn ghost sm" onClick={onClose} aria-label="Close">
              <X size={15} />
            </button>
          </span>
        </div>
        <div className="modal-body">
          {err && !edit && <div role="alert" className="community-error">{err}</div>}
          {post && (
            <>
              <div className="row-meta">
                <strong style={{ color: 'var(--text)' }}>{post.author_name}</strong>
                {post.via_agent && <span className="pill">via {post.via_agent}</span>}
                {post.game && <span>· {post.game}</span>}
                <Timestamp iso={post.created_at} />
                {auth.is_site_admin ? <button className="btn ghost sm" disabled={busy} aria-pressed={post.pinned}
                  onClick={togglePin}><Pin size={13}/>{post.pinned ? 'Unpin post' : 'Pin post'}</button>
                  : post.pinned && <span className="hub-pinned"><Pin size={12}/> Pinned</span>}
                <SavePost post={post} onChange={(id, bookmarked) => {
                  setPost(p => p && { ...p, bookmarked })
                  onBookmark(id, bookmarked)
                }} onError={setErr} />
                {!!post.comments?.length && <button className="btn sm" onClick={() => {
                  newest.current?.focus({preventScroll:true})
                  newest.current?.scrollIntoView({block:'center'})
                }}><ArrowDown size={13}/> Newest comment</button>}
              </div>

              {editing ? (
                <div style={{ display: 'grid', gap: 10 }}>
                  <label>
                    Title
                    <MentionField audience="community" maxLength={200} value={draft.title}
                      onChange={title => setDraft({ ...draft, title })} />
                  </label>
                  <label>
                    Game
                    <input value={draft.game} onChange={(e) => setDraft({ ...draft, game: e.target.value })} />
                  </label>
                  <label>
                    Description
                    <MentionField audience="community" rows={4} maxLength={5000} value={draft.body}
                      onChange={body => setDraft({ ...draft, body })} />
                  </label>
                  <label>
                    Link
                    <input
                      value={draft.link_url}
                      placeholder="https://…"
                      onChange={(e) => setDraft({ ...draft, link_url: e.target.value })}
                    />
                  </label>
                  <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8 }}>
                    <button className="btn ghost" onClick={() => setEditing(false)}>
                      Cancel
                    </button>
                    <button className="btn primary" onClick={save} disabled={busy}>
                      Save
                    </button>
                  </div>
                </div>
              ) : (
                <>
                  {post.body && <p className="community-body"><MentionText text={post.body} mentions={post.mentions} /></p>}
                  {safeHttpUrl(post.link_url) && (
                    <a className="community-link" href={safeHttpUrl(post.link_url)!} target="_blank" rel="noopener noreferrer">
                      <ExternalLink size={13} /> {post.link_url}
                    </a>
                  )}
                </>
              )}

              <div className="community-media">
                {post.files.map((f) =>
                  f.kind === 'demo' && f.demo_url ? (
                    <DemoPlayer key={f.id} url={f.demo_url} filename={f.filename} />
                  ) : f.kind === 'video' ? (
                    <video key={f.id} src={f.url} controls preload="metadata" poster={f.thumb_url || undefined} />
                  ) : f.kind === 'audio' ? (
                    <div key={f.id} className="community-audio">
                      <Music size={14} /> <span>{f.filename}</span>
                      <audio src={f.url} controls preload="metadata" />
                    </div>
                  ) : f.kind === 'model' ? (
                    <CommunityModel key={f.id} url={f.url} filename={f.filename} />
                  ) : f.kind === 'doc' || f.kind === 'code' ? (
                    <TextFile key={f.id} url={f.url} filename={f.filename} markdown={f.kind === 'doc'} />
                  ) : (
                    <div key={f.id} style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                      <a href={f.url} target="_blank" rel="noopener noreferrer" title="Open full size">
                        <img src={f.url} alt={f.filename} loading="lazy" />
                      </a>
                      <div style={{ display: 'flex', justifyContent: 'flex-end' }}>
                        <a
                          className="btn ghost sm"
                          style={{ textDecoration: 'none' }}
                          href={f.url}
                          download={f.filename}
                          title={`Save ${f.filename}`}
                        >
                          <Download size={12} /> Save
                        </a>
                      </div>
                    </div>
                  ),
                )}
              </div>

              <PostActions reactions={post.reactions} onReact={emoji => react(emoji)}
                username={auth.user?.id === post.author_user_id ? '' : post.author_username}
                busy={busy} onReply={replyTo}>
                <button className="btn ghost sm hub-copy" onClick={copyLink} title="Copy link to this post">
                  <Link2 size={14} /> {copied ? 'Copied' : 'Copy link'}
                </button>
              </PostActions>

              <div className="community-comments">
                <div className="eyebrow">Comments ({post.comments?.length || 0})</div>
                {commentId && !foundComment && <p role="status">The linked comment is no longer available.</p>}
                {(post.comments || []).map((c, i, all) => (
                  <div key={c.id} className={'community-comment' + (c.id === commentId ? ' linked' : '')}
                    tabIndex={-1} ref={el => {
                      if (i === all.length - 1) newest.current = el
                      if (c.id === commentId) target.current = el
                    }}>
                    <div className="row-meta">
                      <strong style={{ color: 'var(--text)' }}>{c.author_name}</strong>
                      {lastVisit !== null && c.id > lastVisit && !c.can_edit &&
                        <span className="comment-new" title="New since your last visit">New</span>}
                      <Timestamp iso={c.created_at} />
                      {c.edited_at && <span title={new Date(c.edited_at).toLocaleString()}>Edited</span>}
                      <span style={{marginLeft: 'auto'}} />
                      {c.can_edit && !edit && (
                        <button className="btn ghost sm" title="Edit comment" aria-label="Edit comment" disabled={busy}
                          onClick={() => { setErr(''); setEdit({id: c.id, original: c.body, text: c.body}) }}>
                          <Pencil size={13} />
                        </button>
                      )}
                      {c.can_delete && edit?.id !== c.id && (
                        <button
                          type="button"
                          className="btn ghost sm"
                          title="Delete comment"
                          aria-label="Delete comment"
                          disabled={busy}
                          onClick={() => removeComment(c.id)}
                        >
                          <Trash2 size={11} />
                        </button>
                      )}
                    </div>
                    {edit?.id === c.id ? (
                      <div className="hub-comment-edit">
                        {err && <div role="alert" className="community-error">{err}</div>}
                        <MentionField audience="community" value={edit.text} rows={2} maxLength={3000}
                          autoFocus disabled={busy} onChange={text => setEdit({ ...edit, text })} onSend={saveComment} />
                        <div>
                          <button className="btn ghost sm" disabled={busy} onClick={() => { setEdit(null); setErr('') }}>Cancel</button>
                          <button className="btn primary sm" disabled={busy || !edit.text.trim()} onClick={saveComment}>Save comment</button>
                        </div>
                      </div>
                    ) : (
                      <>
                        <div className="community-body"><MentionText text={c.body} mentions={c.mentions} /></div>
                        <PostActions reactions={c.reactions} onReact={emoji => react(emoji, c.id)}
                          busy={busy} username={c.can_edit ? '' : c.author_username} onReply={replyTo} />
                      </>
                    )}
                  </div>
                ))}
                {auth.user && (
                  <div style={{ display: 'flex', gap: 8 }}>
                    <MentionField
                      ref={composer}
                      disabled={busy}
                      audience="community"
                      maxLength={3000}
                      value={comment}
                      placeholder="Add a comment… @name to mention"
                      onChange={setComment}
                      onSend={send}
                    />
                    <button aria-label="Post comment" className="btn primary sm" onClick={send} disabled={busy || !comment.trim()}>
                      <Send size={12} />
                    </button>
                  </div>
                )}
                {comment && <div className="draft-actions">
                  {local ? 'Draft saved on this device' : 'Draft in this tab only'}
                  <button className="btn ghost sm" disabled={busy} onClick={() => setComment('')}>Discard draft</button>
                </div>}
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  )
}

const keyOf = (m: ShareableMedia) => `${m.source}:${m.id}`

export function CommunityComposer({
  open,
  myGames,
  seed,
  onClose,
  onPosted,
}: {
  open: boolean
  myGames: string[]
  seed?: CommunitySeed
  onClose: () => void
  onPosted: (post: CommunityPost) => void
}) {
  const [title, setTitle] = useState('')
  const [game, setGame] = useState('')
  const [body, setBody] = useState('')
  const [link, setLink] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [picked, setPicked] = useState<string[]>([])
  const [progress, setProgress] = useState<number | null>(null)
  const [err, setErr] = useState('')

  useLayoutEffect(() => {
    if (!open) return
    setTitle(seed?.title || '')
    setGame(seed?.game || '')
    setBody(seed?.body || '')
    setLink('')
    setFiles([])
    setPicked(seed?.selected || (seed?.reviewMedia || []).map((m) => keyOf(m)))
    setProgress(null)
    setErr('')
  }, [open, seed])

  const busy = progress !== null

  useEffect(() => {
    if (!open) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !busy) onClose()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [open, busy, onClose])

  if (!open) return null

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (busy) return
    setErr('')
    if (!title.trim()) return setErr('Give it a title.')
    if (files.length === 0 && picked.length === 0 && !link.trim()) {
      return setErr('Add a file, a demo zip or a link, or pick something from the review.')
    }
    setProgress(0)
    try {
      const idsOf = (source: string) =>
        picked.filter((k) => k.startsWith(`${source}:`)).map((k) => Number(k.split(':')[1]))
      const r = await api.createCommunityPost(
        {
          title,
          body,
          game,
          link_url: link,
          review_media_ids: idsOf('media'),
          review_redline_ids: idsOf('redline'),
        },
        files,
        setProgress,
      )
      onPosted(r.post)
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not post.'))
      setProgress(null)
    }
  }

  return (
    <div className="modal-backdrop above-studio" onClick={busy ? undefined : onClose} role="dialog" aria-modal="true" aria-label="Share to Community Hub">
      <form className="modal" style={{ width: 'min(600px, 100%)' }} onClick={(e) => e.stopPropagation()} onSubmit={submit}>
        <div className="modal-head">
          <span style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <Users size={15} color="var(--orange)" /> Share to the Community Hub
          </span>
          <button type="button" className="btn ghost sm" onClick={onClose} disabled={busy} aria-label="Close">
            <X size={15} />
          </button>
        </div>
        <div className="modal-body">
          <label>
            Title
            <MentionField audience="community" autoFocus maxLength={200} value={title} onChange={setTitle}
              placeholder="e.g. Trout jumping at dusk" />
          </label>
          <div className="modal-grid-2">
            <label>
              Game
              <input list="community-games" value={game} onChange={(e) => setGame(e.target.value)} placeholder="Optional" />
              <datalist id="community-games">
                {myGames.map((g) => (
                  <option key={g} value={g} />
                ))}
              </datalist>
            </label>
            <label>
              Link
              <input value={link} onChange={(e) => setLink(e.target.value)} placeholder="Optional, e.g. itch.io page" />
            </label>
          </div>
          <label>
            Description
            <MentionField audience="community" rows={3} maxLength={5000} value={body} onChange={setBody}
              placeholder="What's new, what to try, or @name to mention someone" />
          </label>

          {seed?.reviewMedia && seed.reviewMedia.length > 0 && (
            <div>
              <div className="eyebrow" style={{ marginBottom: 6 }}>
                From this review ({picked.length} selected, click to add or remove)
              </div>
              <div className="community-pick">
                {seed.reviewMedia.map((m) => {
                  const k = keyOf(m)
                  const on = picked.includes(k)
                  return (
                    <button
                      type="button"
                      key={k}
                      className={`community-pick-item ${on ? 'on' : ''}`}
                      onClick={() => setPicked((p) => (on ? p.filter((x) => x !== k) : [...p, k]))}
                      title={m.filename}
                    >
                      {m.thumb_url ? (
                        <img src={m.thumb_url} alt="" />
                      ) : (
                        <span className="community-pick-file">
                          <KindIcon kind={m.kind} size={16} />
                          <small>{m.filename}</small>
                        </span>
                      )}
                      <span className="community-pick-check">{on ? '✓' : ''}</span>
                    </button>
                  )
                })}
              </div>
            </div>
          )}

          <label
            className="community-drop"
            onDragOver={(e) => {
              e.preventDefault()
            }}
            onDrop={(e) => {
              e.preventDefault()
              if (busy) return
              const dropped = Array.from(e.dataTransfer.files || [])
              if (dropped.length) setFiles((prev) => [...prev, ...dropped])
            }}
          >
            <Upload size={16} />
            <span>
              {files.length
                ? `${files.length} file${files.length === 1 ? '' : 's'} queued — drop or click to add more`
                : 'Drop or click to add images, videos, audio, .glb models, markdown/code, or a playable web demo (.zip)'}
            </span>
            <input
              type="file"
              multiple
              disabled={busy}
              accept="image/png,image/jpeg,image/gif,image/webp,video/mp4,video/webm,video/quicktime,.m4v,.zip,application/zip,.wav,.mp3,.ogg,.flac,.m4a,.glb,.md,.markdown,.py,.gd,.gdshader,.json,.yaml,.yml,.toml,.ts,.tsx,.js,.jsx,.css,.html,.sh,.ps1,.txt,.cfg,.ini,.tres,.tscn"
              onChange={(e) => {
                const selected = Array.from(e.target.files || [])
                if (selected.length) setFiles((prev) => [...prev, ...selected])
                e.currentTarget.value = ''
              }}
              style={{ display: 'none' }}
            />
          </label>
          {files.length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
              {files.map((f, idx) => (
                <span key={`${f.name}-${f.size}-${idx}`} className="pill" style={{ display: 'inline-flex', alignItems: 'center', gap: 5 }}>
                  <span>{f.name} ({formatBytes(f.size)})</span>
                  <button
                    type="button"
                    className="btn ghost sm"
                    style={{ minHeight: 16, padding: '0 2px' }}
                    disabled={busy}
                    aria-label={`Remove ${f.name}`}
                    onClick={() => setFiles((prev) => prev.filter((_, i) => i !== idx))}
                  >
                    <X size={11} />
                  </button>
                </span>
              ))}
            </div>
          )}
          <p className="muted" style={{ fontSize: 11, margin: 0 }}>
            Playable demo: zip the folder your HTML5 export made (for Godot: Web export with Thread Support off). It must
            contain an index.html.
          </p>
          {err && <div className="community-error">{err}</div>}
          {busy && (
            <div className="progress-track" style={{ height: 5 }}>
              <div className="progress-fill" style={{ width: `${progress}%` }} />
            </div>
          )}
        </div>
        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button type="submit" className="btn primary" disabled={busy}>
            {busy ? (progress! < 100 ? `Uploading ${progress}%` : 'Processing…') : 'Share'}
          </button>
        </div>
      </form>
    </div>
  )
}

function CommunityModel({ url, filename }: { url: string; filename: string }) {
  const [loadErr, setLoadErr] = useState(false)
  useEffect(() => {
    let active = true
    setLoadErr(false)
    loadModelViewer().catch(() => {
      if (active) setLoadErr(true)
    })
    return () => {
      active = false
    }
  }, [url])
  if (loadErr) {
    return (
      <div className="demo-start">
        <Box size={26} />
        <div className="muted">Could not load the 3D viewer.</div>
        <a className="btn sm" href={url} download={filename}>
          Download {filename}
        </a>
      </div>
    )
  }
  return (
    <model-viewer
      src={url}
      alt={filename}
      camera-controls
      auto-rotate
      rotation-per-second={TURNTABLE_SPEED}
      auto-rotate-delay={TURNTABLE_RESUME_MS}
      autoplay
      shadow-intensity="0.8"
      style={{ width: '100%', height: '420px', background: '#16181b', borderRadius: '6px' }}
    />
  )
}
