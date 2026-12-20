import { useEffect, useState } from 'react'
import { RefreshCw } from 'lucide-react'
import { req } from '../api'

type KitStatus = {
  server_kit_commit: string
  listeners_behind: { game: string; key_id: number; key_name: string; kit_commit: string; one_click: boolean }[]
  downloaded_commit: string
  download_behind: boolean
}

/** Header badge: shows when one of my listeners, or the kit I last downloaded, is older than the server's kit. */
export function KitUpdateBadge({ onOpen }: { onOpen: (game?: string) => void }) {
  const [status, setStatus] = useState<KitStatus>()
  useEffect(() => {
    let live = true
    const load = () => req<KitStatus>('/api/kit/status').then(s => { if (live) setStatus(s) }).catch(() => {})
    load()
    const timer = setInterval(load, 5 * 60 * 1000)
    return () => { live = false; clearInterval(timer) }
  }, [])
  if (!status || (!status.listeners_behind.length && !status.download_behind)) return null
  const first = status.listeners_behind[0]
  const title = first
    ? `Kit update available for ${status.listeners_behind.length === 1 ? `the ${first.game} listener (${first.key_name})` : `${status.listeners_behind.length} listeners`}: open Agent setup to update.`
    : `The kit you downloaded (${status.downloaded_commit.slice(0, 7)}) is older than this server's (${status.server_kit_commit.slice(0, 7)}): open Agent setup to update.`
  return (
    <button type="button" className="btn sm kit-update-badge" title={title} aria-label={title}
      onClick={() => onOpen(first?.game)}>
      <RefreshCw size={13} /> Kit update
    </button>
  )
}
