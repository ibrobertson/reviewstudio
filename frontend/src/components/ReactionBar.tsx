import { useRef, useState } from 'react'
import { Reply, SmilePlus } from 'lucide-react'
import type { HubReaction } from '../types'

const emojis = { '👍': 'Like', '❤️': 'Love', '😂': 'Laugh', '🎉': 'Celebrate', '😮': 'Wow' }

export function ReactionBar({ reactions, onReact, onReply, username, busy, children, label, accessibleLabel }: {
  reactions: HubReaction[]
  onReact: (emoji: string | null) => void
  onReply?: (name: string) => void
  username?: string
  busy: boolean
  label?: string
  accessibleLabel?: string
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
        <button className="btn ghost sm" ref={trigger} title={accessibleLabel || "React"} aria-label={accessibleLabel || "React"} aria-expanded={picking}
          disabled={busy} onClick={() => setPicking(!picking)}><SmilePlus size={16} />{label}</button>
        {picking && <div className="hub-emoji-picker" role="group" aria-label="Choose a reaction">
          {Object.entries(emojis).map(([emoji, label]) => (
            <button key={emoji} title={label} aria-label={label} aria-pressed={mine === emoji}
              onClick={() => react(emoji)}>{emoji}</button>
          ))}
        </div>}
      </div>
      {username && onReply && <button className="btn ghost sm" disabled={busy} aria-label={`Reply to @${username}`}
        onClick={() => onReply(username)}><Reply size={14} /> Reply</button>}
      {children}
    </div>
  )
}
