import { useState } from 'react'
import { formatRelativeTime, studioDate } from '../api'

export function Timestamp({ iso }: { iso: string }) {
  const [full, setFull] = useState(false)
  const date = studioDate(iso)
  if (Number.isNaN(date.getTime())) return <>{iso}</>
  const exact = date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'long' })
  return <button type="button" className="timestamp" title={exact} aria-pressed={full}
    onClick={e => { e.stopPropagation(); setFull(!full) }}>
    <time dateTime={date.toISOString()}>{full ? exact : formatRelativeTime(iso)}</time>
  </button>
}
