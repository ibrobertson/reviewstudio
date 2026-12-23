import type { MentionUser } from './types'

// Keep the boundary and handle characters in sync with backend/mentions.py.
export const mentionPattern = /(?<![\p{L}\p{N}_@.])@([a-z0-9][a-z0-9._-]{1,31})/giu

export function addressedReply(text: string, username: string, limit: number) {
  for (const [, name] of text.matchAll(mentionPattern)) {
    const handle = name.toLowerCase()
    if (handle === username || handle.replace(/[.-]+$/, '') === username) return text
  }
  const next = '@' + username + ' ' + text
  return next.length <= limit ? next : null
}

export function mentionAt(text: string, caret: number) {
  const match = text.slice(0, caret).match(/(?<![\p{L}\p{N}_@.])@([a-z0-9][a-z0-9._-]{0,31})?$/iu)
  if (!match) return null
  const start = caret - match[0].length
  // Replace the whole handle when editing in the middle, leaving punctuation intact.
  const tail = text.slice(caret).match(/^[a-z0-9._-]*/i)![0].replace(/[.-]+$/, '')
  return { start, end: caret + tail.length, query: (match[1] || '').toLowerCase() }
}

export function matchingUsers(users: MentionUser[], query: string, room: number) {
  const rank = (u: MentionUser) => {
    if (u.username === query) return 0
    if (u.username.startsWith(query)) return 1
    if (u.display_name.toLowerCase().startsWith(query)) return 2
    return 3
  }
  return users.filter(u => u.username.length <= room &&
    (u.username.includes(query) || u.display_name.toLowerCase().includes(query))
  ).sort((a, b) => rank(a) - rank(b))
}

export function insertMention(text: string, token: { start: number; end: number }, username: string, limit: number) {
  const before = text.slice(0, token.start) + '@' + username
  const after = text.slice(token.end)
  if (before.length + after.length > limit) return null
  const space = !after && before.length < limit ? ' ' : ''
  return { text: before + space + after, caret: before.length + (space || after.startsWith(' ') ? 1 : 0) }
}
