import { useState } from 'react'
import { Check, ClipboardCopy, FileDiff } from 'lucide-react'

type Props = {
  commitSha?: string
  branch?: string
  diffStat?: string
  diffText?: string
  defaultOpen?: boolean
}

function lineClass(line: string): string {
  if (line.startsWith('diff --git ') || line.startsWith('index ')) return 'diff-hdr'
  if (line.startsWith('+++ ') || line.startsWith('--- ')) return 'diff-file'
  if (line.startsWith('@@')) return 'diff-hunk'
  if (line.startsWith('+')) return 'diff-add'
  if (line.startsWith('-')) return 'diff-del'
  return 'diff-ctx'
}

export function GitDiffCard({ commitSha, branch, diffStat, diffText, defaultOpen = true }: Props) {
  const [open, setOpen] = useState(defaultOpen)
  const [copied, setCopied] = useState(false)

  if (!diffStat && !diffText) return null

  const lines = diffText ? diffText.split('\n') : []

  async function copyDiff() {
    try {
      await navigator.clipboard.writeText(diffText || diffStat || '')
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2000)
    } catch {
      // ignore
    }
  }

  return (
    <div className="panel git-diff-card">
      <div className="panel-heading">
        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
          <FileDiff size={15} color="var(--blue)" />
          <strong>Git diff</strong>
          {branch && <span className="pill mono">{branch}</span>}
          {commitSha && (
            <span className="pill mono" title={commitSha}>
              {commitSha.slice(0, 12)}
            </span>
          )}
        </div>
        <div style={{ display: 'flex', gap: 6 }}>
          <button type="button" className="btn ghost sm" onClick={copyDiff}>
            {copied ? <Check size={12} /> : <ClipboardCopy size={12} />}
            {copied ? 'Copied' : 'Copy diff'}
          </button>
          {diffText && (
            <button type="button" className="btn sm" onClick={() => setOpen((v) => !v)}>
              {open ? 'Hide diff' : 'Show diff'}
            </button>
          )}
        </div>
      </div>

      {diffStat && <pre className="git-diff-stat">{diffStat}</pre>}

      {open && lines.length > 0 && (
        <div className="git-diff-body" role="region" aria-label="Unified git diff">
          <pre>
            {lines.map((line, i) => (
              <span key={i} className={`diff-line ${lineClass(line)}`}>
                {line || ' '}
                {'\n'}
              </span>
            ))}
          </pre>
        </div>
      )}
    </div>
  )
}
