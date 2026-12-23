import { useState } from 'react'

function read(key: string) {
  try { return key ? localStorage.getItem(key) || '' : '' }
  catch { return '' }
}

// Scope unfinished text to the signed-in person and conversation. Never store guests' replies.
export function useDraft(user: number | null | undefined, target: string) {
  const key = user ? 'reviewstudio.draft.' + user + '.' + target : ''
  const [draft, setDraft] = useState(() => ({ key, text: read(key), local: !!key }))
  if (draft.key !== key) setDraft({ key, text: read(key), local: !!key })

  function change(text: string) {
    let local = !!key
    try {
      if (key && text) localStorage.setItem(key, text)
      else if (key) localStorage.removeItem(key)
    } catch { local = false }
    setDraft({ key, text, local })
  }

  return { text: draft.key === key ? draft.text : '', change, local: draft.local }
}
