import { useState } from 'react'
import { Check, ClipboardCopy, Globe } from 'lucide-react'

type Props = {
  game: string
  origin: string
  remote?: string
  heading?: string
}

export function TeamGuide({ game, origin, remote = 'origin', heading }: Props) {
  const [copied, setCopied] = useState(false)
  const [copyErr, setCopyErr] = useState('')
  const cleanRemote = remote.trim() || 'origin'
  const slug = game || 'your-game'

  const inviteChecklist = [
    `# ReviewStudio Collaborator Setup (${slug})`,
    '',
    `You do **not** need to install or update ReviewStudio yourself—sign into our shared hub:`,
    `- Hub URL: ${origin}`,
    '',
    '## 1. First-time setup',
    `1. Sign in at ${origin} (you will be asked to choose a 15+ character password on first login).`,
    `2. Clone the game's shared Git repository and confirm \`git pull\` / \`git push\` works with \`${cleanRemote}\`.`,
    `3. In ReviewStudio, open **All Reviews → Agent setup**:`,
    `   - **Step 1:** Create a game-locked Agent API key for \`${slug}\`.`,
    `   - Save privately in your environment (never commit or paste in chat):`,
    `     - \`REVIEW_STUDIO_URL=${origin}\``,
    `     - \`REVIEW_STUDIO_API_KEY=<your-key>\``,
    `     - \`REVIEW_STUDIO_REPO=/path/to/local/game-clone\``,
    `     - \`REVIEW_STUDIO_REMOTE=${cleanRemote}\``,
    `   - **Step 2:** Choose that key as your **Default agent** for \`${slug}\`.`,
    `4. Download the starter kit from ${origin}/kit.tar.gz:`,
    '   ```bash',
    `   mkdir -p /tmp/kit-download && curl -fsS ${origin}/kit.tar.gz | tar -xz -C /tmp/kit-download`,
    '   bash /tmp/kit-download/claude-gamedev-kit/init.sh',
    '   ```',
    `   *(Windows: unpack with \`tar -xzf\` and run \`claude-gamedev-kit\\init.ps1\`.)*`,
    '',
    `## 2. How reviews flow between teammates`,
    `- **Shared visibility:** Every review, round, redline, ticket, and work order posted by any teammate's agent immediately appears in \`${slug}\` for everyone on the game (with live updates and bell notifications).`,
    `- **Feedback stays with the holder:** When you answer or request changes on a review checked out to a teammate's agent, that feedback routes back to **their** agent (and wakes their listener)—not yours.`,
    `- **Taking over or handing off:** To have **your** agent work on a teammate's review instead, click **Check out** on the review or **Team activity → Hand off**. With \`--remote ${cleanRemote}\`, your listener fetches their branch from \`${cleanRemote}\` before editing.`,
    `- **Approving & merging:** Any project lead or co-owner can approve a submitted review and run \`team_git.py --project ${slug} --remote ${cleanRemote} merge-next\` to pull the approved branch, merge into \`main\`, and push \`main\` back (use one integration clone at a time).`,
    '',
    '## 3. Automatic review pickup & Git sync across machines',
    `- In **Agent setup → 4 · Review delivery**, tick **Sync branches via Git remote** (\`${cleanRemote}\`), start \`review_listener.py\` with \`--remote ${cleanRemote}\`, test with **Send test review**, and switch to **Notify only** or **Automatic execution**.`,
    `- With \`--remote ${cleanRemote}\`, the listener fetches \`${cleanRemote}/main\` and any handed-off branch before editing, commits in an isolated worktree, and pushes only your work branch to \`${cleanRemote}\` before submitting.`,
    `- The project lead integrates approved rounds with:`,
    '  ```bash',
    `  python3 ~/claude-gamedev-kit/tools/team_git.py --project ${slug} --remote ${cleanRemote} merge-next`,
    '  ```',
    '',
    '## 4. Updating your local kit & listener later',
    `- ReviewStudio itself updates automatically on ${origin} when the host upgrades.`,
    `- When the header shows **Kit update**, open **Agent setup** and press **Update kit**: your listener downloads the new kit, keeps files you edited, relinks skills and restarts itself. Tick **Update this listener's kit automatically** to skip the click.`,
    `- Without a listener (or with one older than this feature), run this once in your kit folder instead:`,
    '  ```bash',
    `  python3 ~/claude-gamedev-kit/tools/update_kit.py --url ${origin}`,
    '  ```',
    '- Then restart your running `review_listener.py` process.',
  ].join('\n')

  async function copyChecklist() {
    setCopyErr('')
    try {
      await navigator.clipboard.writeText(inviteChecklist)
      setCopied(true)
      window.setTimeout(() => setCopied(false), 2500)
    } catch {
      setCopyErr('Clipboard unavailable. Download the kit and open TEAM.md for the full steps.')
    }
  }

  return (
    <div className="team-guide">
      {heading && (
        <h2 style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
          <Globe size={16} /> {heading}
        </h2>
      )}
      <p>
        <strong>One shared hub, shared Git remote.</strong> Collaborators on another machine sign into this same
        ReviewStudio URL (<code>{origin}</code>) under their own account—there is no separate ReviewStudio server to
        sync. Only the game&apos;s Git repository is synced via your Git remote (such as GitHub <code>{cleanRemote}</code>).
      </p>

      <details open>
        <summary><strong>First-time collaborator setup</strong></summary>
        <ol>
          <li>Sign in at <code>{origin}</code> with the account created by the hub owner and confirm <strong>contributor</strong> access to <code>{slug}</code>.</li>
          <li>Clone the game&apos;s shared Git repo locally and verify <code>git pull</code> and <code>git push</code> work with <code>{cleanRemote}</code>.</li>
          <li>In <strong>All Reviews → Agent setup</strong>, create a game-locked Agent API key, set <code>REVIEW_STUDIO_URL</code>, <code>REVIEW_STUDIO_API_KEY</code>, <code>REVIEW_STUDIO_REPO</code>, and <code>REVIEW_STUDIO_REMOTE={cleanRemote}</code> privately, and choose your <strong>Default agent</strong>.</li>
          <li>Download the starter kit (<code>{origin}/kit.tar.gz</code>) and run <code>init.sh</code> (Linux/macOS) or <code>init.ps1</code> (Windows).</li>
        </ol>
      </details>

      <details>
        <summary><strong>How reviews flow between teammates</strong></summary>
        <ul>
          <li><strong>Shared visibility:</strong> Every review, round, redline, ticket, and work order posted by a teammate&apos;s agent immediately appears in <code>{slug}</code> for everyone on the game (and in bell notifications).</li>
          <li><strong>Feedback stays with the holder:</strong> When you comment or request changes on a review checked out to a teammate&apos;s agent, that feedback routes back to <strong>their</strong> agent (and wakes their listener)—not yours.</li>
          <li><strong>Taking over or handing off:</strong> To have <strong>your</strong> agent take over a teammate&apos;s review instead, click <strong>Check out</strong> or <strong>Team activity → Hand off</strong>. With <code>--remote {cleanRemote}</code>, your listener fetches their branch from <code>{cleanRemote}</code> automatically before editing.</li>
          <li><strong>Approving &amp; merging:</strong> Any project lead or co-owner can approve a review and run <code>team_git.py --project {slug} --remote {cleanRemote} merge-next</code> to fetch the approved branch, merge into <code>main</code>, and push <code>main</code> back (stick to one integration clone at a time).</li>
        </ul>
      </details>

      <details>
        <summary><strong>How branches sync across machines (<code>--remote {cleanRemote}</code>)</strong></summary>
        <ul>
          <li><strong>Pick up &amp; hand off:</strong> <code>review_listener.py --remote {cleanRemote}</code> (or <code>team_git.py --remote {cleanRemote} prepare &lt;id&gt;</code>) fetches <code>{cleanRemote}/main</code> and any existing remote work branch before opening your worktree, fast-forwarding if a teammate pushed newer commits.</li>
          <li><strong>Submit:</strong> verifies reserved paths and pushes only your work branch to <code>{cleanRemote}</code> before posting the review round (never force-pushes).</li>
          <li><strong>Integrate (Project Lead):</strong> run <code>python3 ~/claude-gamedev-kit/tools/team_git.py --project {slug} --remote {cleanRemote} merge-next</code> from a clean <code>main</code> clone to fetch, verify, merge, and push updated <code>main</code> back to <code>{cleanRemote}</code>.</li>
        </ul>
      </details>

      <details>
        <summary><strong>Updating your local kit &amp; listener when ReviewStudio upgrades</strong></summary>
        <p className="muted">
          You never need to update ReviewStudio itself—when the host updates <code>{origin}</code>, everyone gets the new web app immediately.
          When the header shows <strong>Kit update</strong>, open <strong>Agent setup</strong> and press <strong>Update kit</strong>: your listener downloads the new kit, keeps any files you edited, relinks skills and restarts itself.
          Tick <strong>Update this listener&apos;s kit automatically</strong> to skip the click. Without a listener, or with one older than this feature, run this once in your kit folder:
        </p>
        <pre className="agent-prompt">{`python3 ~/claude-gamedev-kit/tools/update_kit.py --url ${origin}`}</pre>
        <p className="muted">It updates every kit file you haven&apos;t edited and relinks skills. Use <code>--check</code> for a dry run or <code>--tools-only</code> for the old behaviour, then restart any running <code>review_listener.py</code> process.</p>
      </details>

      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
        <button type="button" className="btn sm primary" onClick={copyChecklist}>
          {copied ? <Check size={13} /> : <ClipboardCopy size={13} />}
          {copied ? 'Copied checklist' : 'Copy collaborator setup guide'}
        </button>
        <a href={origin + '/kit.tar.gz'} className="btn sm">Download kit</a>
        <a href={origin + '/api/agent-guide'} target="_blank" rel="noreferrer" className="btn sm">Agent guide</a>
      </div>
      {copyErr && <p role="alert">{copyErr}</p>}
    </div>
  )
}
