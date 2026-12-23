import { useEffect, useId, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react'
import { api } from '../api'
import { addressedReply, insertMention, matchingUsers, mentionAt, mentionPattern } from '../mentions'
import type { MentionUser, ReplyTargetType } from '../types'

/** Highlight only the names the server matched when this item was saved. */
export function MentionText({ text, mentions = [] }: { text: string; mentions: string[] }) {
  const known = new Set(mentions)
  const parts: React.ReactNode[] = []
  let last = 0
  for (const m of text.matchAll(mentionPattern)) {
    const raw = m[1].toLowerCase()
    const name = known.has(raw) ? raw : raw.replace(/[.-]+$/, '')
    if (!known.has(name)) continue
    parts.push(text.slice(last, m.index))
    last = m.index + 1 + name.length
    parts.push(<span key={m.index} className="mention">{text.slice(m.index, last)}</span>)
  }
  return <>{parts}{text.slice(last)}</>
}

type Editor = HTMLInputElement | HTMLTextAreaElement
export type ReplyEditor = { replyTo: (username: string) => boolean }
type Props = {
  ref?: React.Ref<ReplyEditor>
  disabled?: boolean
  audience: 'community' | ReplyTargetType | null
  targetId?: string | number
  value: string
  onChange: (text: string) => void
  onSend?: () => void
  rows?: number
  maxLength: number
  placeholder?: string
  autoFocus?: boolean
}

export function MentionField({ ref, disabled, audience, targetId, value, onChange, onSend, rows, maxLength, placeholder, autoFocus }: Props) {
  const id = useId()
  const field = useRef<HTMLSpanElement>(null)
  const selection = useRef<number | null>(null)
  const restore = useRef<number | null>(null)
  const [caret, setCaret] = useState<number | null>(null)
  const [users, setUsers] = useState<MentionUser[]>([])
  const [active, setActive] = useState(0)
  const token = audience && caret != null ? mentionAt(value, caret) : null
  const looking = !!token

  useImperativeHandle(ref, () => ({
    replyTo(username) {
      const input = field.current?.querySelector<Editor>('textarea, input')
      const next = addressedReply(value, username, maxLength)
      if (!input || next === null) return false
      onChange(next)
      setCaret(null)
      input.focus()
      input.setSelectionRange(input.value.length, input.value.length)
      input.scrollIntoView({ block: 'nearest' })
      return true
    },
  }))

  // Fetch once per @, not on every keystroke. Never send draft text to the server.
  useEffect(() => {
    if (!audience || !looking) return
    const controller = new AbortController()
    api.mentionUsers(audience, String(targetId ?? ''), controller.signal)
      .then(({ users }) => { if (!controller.signal.aborted) setUsers(users) })
      .catch(() => {}) // A failed lookup must leave normal editing and submission available.
    return () => {
      controller.abort()
      setUsers([])
    }
  }, [audience, targetId, looking])

  const options = token ? matchingUsers(users, token.query, maxLength - value.length + token.end - token.start - 1) : []
  const visible = options.length > 0
  const selected = active < options.length ? active : 0
  useLayoutEffect(() => {
    if (restore.current != null) {
      const input = field.current?.querySelector<Editor>('textarea, input')
      input?.focus()
      input?.setSelectionRange(restore.current, restore.current)
      selection.current = restore.current
      restore.current = null
    }
    if (visible) document.getElementById(id + '-' + selected)?.scrollIntoView({ block: 'nearest' })
  }, [id, visible, selected])

  const track = (input: Editor, changed = false) => {
    const next = input.selectionStart === input.selectionEnd ? input.selectionStart : null
    // React can emit select on keyup after Escape or an arrow without a caret move.
    if (!changed && next === selection.current) return
    selection.current = next
    setCaret(next)
    setActive(0)
  }
  const choose = (user: MentionUser) => {
    const next = token && insertMention(value, token, user.username, maxLength)
    if (!next) return
    restore.current = next.caret
    onChange(next.text)
    setCaret(null)
  }
  const props = {
    value, maxLength, placeholder, autoFocus, disabled,
    'aria-autocomplete': audience ? 'list' as const : undefined,
    'aria-controls': visible ? id : undefined,
    'aria-activedescendant': visible ? id + '-' + selected : undefined,
    onBlur: () => { selection.current = null; setCaret(null) },
    onSelect: (e: React.SyntheticEvent<Editor>) => track(e.currentTarget),
    onChange: (e: React.ChangeEvent<Editor>) => {
      onChange(e.currentTarget.value)
      track(e.currentTarget, true)
    },
    onKeyDown: (e: React.KeyboardEvent<Editor>) => {
      if (audience !== 'community') e.stopPropagation() // Keep review shortcuts out of replies.
      if (e.nativeEvent.isComposing) return
      if (visible && !e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey
          && ['ArrowDown', 'ArrowUp', 'Enter', 'Escape'].includes(e.key)) {
        e.stopPropagation()
        e.preventDefault()
        if (e.key === 'Enter') choose(options[selected])
        else if (e.key === 'Escape') setCaret(null)
        else setActive((selected + (e.key === 'ArrowDown' ? 1 : -1) + options.length) % options.length)
      } else if (onSend && e.key === 'Enter' && (rows ? e.ctrlKey || e.metaKey : !e.shiftKey)) {
        e.preventDefault()
        onSend()
      }
    },
  }

  return (
    <span className="mention-field" ref={field}>
      {rows ? <textarea rows={rows} {...props} /> : <input {...props} />}
      {visible && (
        <span id={id} role="listbox" aria-label="Mention someone" className="mention-options">
          {options.map((user, i) => (
            <span id={id + '-' + i} role="option" key={user.username} aria-selected={i === selected}
              onMouseDown={e => e.preventDefault()}
              onClick={e => { e.preventDefault(); choose(user) }}>
              {user.display_name && user.display_name !== user.username && <span>{user.display_name}</span>}
              <span className="mention">@{user.username}</span>
            </span>
          ))}
        </span>
      )}
    </span>
  )
}
