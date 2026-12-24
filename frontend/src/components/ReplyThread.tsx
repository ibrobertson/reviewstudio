import { useRef, useState } from 'react'
import { Bot, MessageCircle, Reply, Send, Trash2 } from 'lucide-react'
import { api } from '../api'
import { DiscussionActions } from './Discussion'
import { useDraft } from '../useDraft'
import { Timestamp } from './Timestamp'
import type { ReplyItem, ReplyTargetType } from '../types'
import { errorMessage } from '../utils'
import { MentionField, MentionText, type ReplyEditor } from './Mentions'

interface Props {
  targetType: ReplyTargetType
  targetId: string | number
  replies: ReplyItem[]
  /** Whether this viewer may write a reply here. */
  canReply: boolean
  /** The viewer owns the game: may delete any reply and send replies to agents. */
  isOwner: boolean
  /** Signed-in viewer's account id, to offer Delete on their own replies. */
  currentUserId?: number | null
  /** Name to sign replies with when the viewer is a guest on a share link. */
  guestName?: string
  /** Called after a reply is added, deleted or sent to agents, with a short message. */
  onChanged: (message: string) => void
  /** Start opened (otherwise only a "Reply" / "N replies" link shows). */
  defaultOpen?: boolean
}

export function ReplyThread({
  targetType,
  targetId,
  replies,
  canReply,
  isOwner,
  currentUserId,
  guestName = '',
  onChanged,
  defaultOpen = false,
}: Props) {
  const [open, setOpen] = useState(defaultOpen)
  const { text, change: setText, local } = useDraft(canReply ? currentUserId : null, targetType + '.' + targetId)
  const editor = useRef<ReplyEditor>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')

  if (!open) {
    if (replies.length === 0 && !canReply) return null
    return (
      <button type="button" className="btn ghost sm reply-toggle" onClick={() => setOpen(true)}>
        <MessageCircle size={12} />
        {text ? 'Resume draft' : replies.length === 0 ? 'Reply' : replies.length === 1 ? '1 reply' : `${replies.length} replies`}
      </button>
    )
  }

  const send = async () => {
    const body = text.trim()
    if (!body || busy) return
    setBusy(true)
    setErr('')
    try {
      await api.createReply({
        target_type: targetType,
        target_id: String(targetId),
        body,
        author_name: guestName || undefined,
      })
      setText('')
      onChanged('Reply posted')
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not post the reply.'))
    } finally {
      setBusy(false)
    }
  }

  const handleForward = async (r: ReplyItem) => {
    if (busy) return
    setBusy(true)
    setErr('')
    try {
      await api.forwardReply(r.id)
      onChanged(`Sent ${r.author_name}'s reply to agent inbox`)
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not forward the reply.'))
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async (r: ReplyItem) => {
    if (busy || !window.confirm('Delete this reply?')) return
    setBusy(true)
    setErr('')
    try {
      await api.deleteReply(r.id)
      onChanged('Reply deleted')
    } catch (ex) {
      setErr(errorMessage(ex, 'Could not delete the reply.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="reply-thread">
      {replies.map((r) => {
        const mine = currentUserId != null && r.author_user_id === currentUserId && r.author_role !== 'agent'
        return (
          <div className={`reply ${r.author_role}`} key={r.id}>
            <div className="reply-head">
              <strong>
                {r.author_role === 'agent' && <Bot size={11} style={{ verticalAlign: -1, marginRight: 3 }} />}
                {r.author_name}
              </strong>
              {r.author_role === 'owner' && <span className="pill green reply-tag">creator</span>}
              {r.author_role === 'agent' && <span className="pill blue reply-tag">agent</span>}
              {r.author_role === 'guest' && <span className="pill reply-tag">guest</span>}
              <Timestamp iso={r.created_at} />
              {r.forwarded_at && (
                <span className="muted" title="Sent to the creator's agents">
                  · {r.collected_at ? `picked up by ${r.collected_by || 'agent'}` : 'sent to agent'}
                </span>
              )}
              <span style={{ marginLeft: 'auto', display: 'flex', gap: 2 }}>
                {canReply && currentUserId && !mine && r.author_username && r.author_role !== 'agent' && (
                  <button type="button" className="btn ghost sm" disabled={busy}
                    aria-label={`Reply to @${r.author_username}`} onClick={() => {
                      setErr(editor.current?.replyTo(r.author_username) ? '' : 'Make room in your draft for the mention.')
                    }}>
                    <Reply size={13} /> Reply
                  </button>
                )}
                {isOwner && !r.forwarded_at && r.author_role !== 'owner' && r.author_role !== 'agent' && (
                  <button
                    type="button"
                    className="btn ghost sm"
                    title="Send this reply to your AI agents"
                    disabled={busy}
                    onClick={() => handleForward(r)}
                  >
                    <Send size={11} />
                  </button>
                )}
                {(isOwner || mine) && (
                  <button
                    type="button"
                    className="btn ghost sm"
                    title="Delete reply"
                    disabled={busy}
                    onClick={() => handleDelete(r)}
                  >
                    <Trash2 size={11} />
                  </button>
                )}
              </span>
            </div>
            <div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>
              <MentionText text={r.body} mentions={r.mentions} />
            </div>
            {currentUserId && <DiscussionActions kind="reply" item={r} canReact={canReply} />}
          </div>
        )
      })}

      {canReply ? (
        <div className="reply-compose">
          <MentionField
            ref={editor}
            disabled={busy}
            audience={currentUserId == null ? null : targetType}
            targetId={targetId}
            rows={2}
            value={text}
            maxLength={4000}
            placeholder="Reply… (@name to mention someone, Ctrl+Enter to send)"
            onChange={setText}
            onSend={send}
          />
          {currentUserId && text && <div className="draft-actions">
            {local ? 'Draft saved on this device' : 'Draft in this tab only'}
            <button className="btn ghost sm" disabled={busy} onClick={() => setText('')}>Discard draft</button>
          </div>}
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            {err && (
              <span role="alert" style={{ color: 'var(--red)', fontSize: 11.5 }}>
                {err}
              </span>
            )}
            <span style={{ marginLeft: 'auto', display: 'flex', gap: 6 }}>
              <button type="button" className="btn ghost sm" onClick={() => setOpen(false)}>
                Hide
              </button>
              <button type="button" className="btn primary sm" onClick={send} disabled={busy || !text.trim()}>
                <Send size={11} /> {busy ? 'Sending…' : 'Reply'}
              </button>
            </span>
          </div>
        </div>
      ) : (
        <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          {err && (
            <span role="alert" style={{ color: 'var(--red)', fontSize: 11.5 }}>
              {err}
            </span>
          )}
          <button type="button" className="btn ghost sm" onClick={() => setOpen(false)}>
            Hide
          </button>
        </div>
      )}
    </div>
  )
}
