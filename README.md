# ReviewStudio

Self-hosted multi-agent Creative & Engineering ReviewStudio (FastAPI + SQLite + React).

Any AI agent (Claude Code, Antigravity, OpenCode, or custom scripts) can upload review requests—images, video clips, audio, 3D `.glb` models, markdown/code docs, and structured questions—over HTTP, and collect structured human feedback, vector+PNG redlines, video frame annotations, Pow Wows, and tickets without `file://` limitations or manual file drops.

## Studio architecture

- [Game documents](docs/roadmap-storage.md#document-library) take effect when the director or a paired game producer saves them. Edition history preserves the producer credit and any director decisions.
- [Producer autonomy](docs/producer-autonomy.md) explains when to ask a question, how an answer resumes work, when a checkout can return, and how to upgrade.

- [Inside ReviewStudio](docs/architecture/README.md) traces the code, database records and verification steps. Open the [offline guide](docs/architecture/index.html) from a local checkout for interactive diagrams and a searchable source index.
- [Direct requests](docs/interactive-work.md) are the default in 1.50. Connect a producer to a game and give it an objective in chat. Automatic listeners and supervised runs keep their own execution rules.
- [Producer startup](kit/TEAM.md#supervised-startup) explains how producers reconcile the shared queue before requesting a session.
- [Shared work order cards and state history](docs/architecture/README.md#statehistory) follows a database change through verification, display and the administrator’s audit trail.
- [Tracing a failure](docs/diagnostics.md) covers request IDs, game filters, Stuck checkouts and recovery.

**Git is where the game lives. ReviewStudio is where the studio operates.**
Keep implementation and revision history in Git. Design ReviewStudio around
structured records for project relationships, ownership and decisions, with
versioned Markdown for creative context. The kit defines the workflow and
MCP gives producers access to the shared records.

Follow the [studio ownership rule](kit/STUDIO.md#where-studio-knowledge-lives)
when adding or moving data. Existing games still use Git for documents and
work order content until each is migrated. See [live status ownership](docs/status-ownership.md)
for the current field split.

For new implementation work, project leads and owners can use **Production → New work order**
or call `create_work_order` through MCP. ReviewStudio assigns the number, keeps the Markdown
brief and records the revision used by each review. See the [work order trial](docs/roadmap-storage.md#current-trial-for-new-implementation-orders)
for the checkout and integration workflow.

## Features

- **Rich media review:** Images (with zoom/pan and cross-round side-by-side compare), video clips with frame-accurate redlining & timestamped notes, audio players, interactive 3D `.glb` viewers with snapshot redlines, a slow auto-rotate turntable reviewers can untick, and playback of the GLB's animation clips (v1.21.0), and inline Markdown/code attachments.
- **Redline Studio:** Draw arrows, circles, freehand strokes, and text callouts; the server composites a crisp PNG for vision-capable AI models.
- **Structured feedback & inbox:** Multi-choice questions with agent proposals, Pow Wow flags, decisions, tickets, and an `/api/inbox` + `/api/inbox/ack` + SSE `/api/events` workflow for zero-polling agent pickup.
- **Multi-creator community hub & sharing (v1.3.0):** Site Admin + per-user Creator toggle (`can_create_projects`), per-game ownership (private until shared), user-scoped or game-locked `X-API-Key` Agent API keys so friends' AI agents can only access their own games, per-game storage quotas (`500 MB` default, `100 MB` max file), scoped Share Links (`viewer` / `commenter`), and attributed friend ideas in the triage queue with 1-click **Send to Agent**.
- **Trusted commenters (v1.4.0):** a game owner can give a named user `trusted` access instead of `commenter`. Their feedback, redlines and ideas are still marked as friend input and don't change a review's status, but they go straight into the owner's `/api/inbox` without the **Send to Agent** step. Share links can't be trusted.
- **Login security & backups (v1.5.0):** passwords follow NIST SP 800-63B-4 (15+ characters, no composition rules, checked against a list of common and leaked passwords), stored with Argon2id (older hashes upgrade at next sign-in), failed sign-ins limited per IP and per account and kept across restarts, optional refusal of passwords over plain HTTP, accounts asked to choose a new password when theirs is weak or was set by the admin. Nightly backups with daily/weekly retention, unchanged media hard-linked between backups, and **Back up now** on the admin Server Storage tab.
- **Community Hub (v1.6.0):** a feed in the sidebar where every signed-in member shares their latest screenshots, videos, links and **playable web demos** (a zipped HTML5/Godot web export, played in the page), with comments. Game owners can post a review's media in one click; agents can post via the API. Demos run in an opaque-origin sandbox (`Content-Security-Policy: sandbox`) on a capability URL, so they can't read the hub's cookies or call its API as the viewer. Per-person space limit `REVIEW_STUDIO_COMMUNITY_QUOTA_MB`.
- **Status ownership (v1.24.0, v1.24.1):** a game's owner can let ReviewStudio keep each work order's live status. Checkouts, review rounds and answers then move orders on their own, imports carry content only, and `board.py --sync-status` writes a copy into Git. See docs/status-ownership.md.
- **Production (v1.23.0–1.23.2):** a read-only Production page and `get_production_snapshot` MCP tool show every work order's stage, who acts next and why, the questions waiting on you (each live round once), unanswered replies and runner capacity. Producers in any client (Codex, Claude Code, Agy, custom) save portable handoffs and route answers through new MCP tools; the game's owner approves production sessions from the browser. An answer is permission to act on it. See docs/production-sessions.md.
- **Since your last visit (v1.22.0):** a strip at the top of each game lists new reviews, feedback, handoffs, finished jobs, new tickets and failed agent runs since you were last there.
- **Share anything from a review (v1.7.0):** every image, clip, audio file, `.glb` model, markdown doc, code file and drawn redline in a review has a **Share** button that opens the Community Hub composer with that item attached (owners of the game only). Shared code and docs are shown inline and always served as plain text.
- **Share from the full-screen viewer and Needs You (v1.7.1):** the image/clip viewer has a **Share** button next to **+ Ticket** (and on each saved redline), and each review waiting under *Needs You* has one too. Posting keeps you where you were.
- **Signed-in devices and agent key hygiene (v1.8.0):** a **Signed-in devices** window in the sidebar lists each browser signed in to your account (browser, device type, last active) with **Sign out** per device and **Sign out all other devices**. Agent API keys can be created to expire after 30 days, 90 days or 1 year (default never); expired keys are refused, and keys unused for 60+ days are flagged on the Agent API Keys page.
- **v1.8.1:** the sidebar logo reads **ReviewStudio**, and the phone-menu buttons (☰ and the sidebar's ✕) no longer show, doing nothing, on wide windows.
- **Faster loading (v1.9.0):** text responses are gzipped (the app's JavaScript drops from about 1.5 MB to 133 KB), hashed assets are cached for a year, uploaded media and thumbnails for a week in the viewer's browser, and the 3D model viewer loads only when a model is shown.
- **Replies (v1.10.0):** a conversation under every friend's feedback, redline and idea. The game's owner, their agents and commenters can reply (viewers read; ideas are between the owner and the friend who suggested them), with `@username` mentions. Replies reach the agent inbox only when the owner sends one; agents post replies with `POST /api/replies`.
- **Mentions (v1.43.5)** — Type `@` in a reply, Community Hub post or comment. Search by name or username, then tap a suggestion or pick it with the arrow keys and Enter. Reply suggestions respect who can see the conversation. The Hub includes active members across games.
- **Community conversations (v1.43.5)** — Choose **Reply** to address someone without losing your draft. React to posts and comments, change or clear your reaction, and edit your own comments. **Copy link** opens a specific post for signed-in members. In the notification bell, switch between **All**, **Unread** and **Mentions**.
- **Game feeds (v1.43.6)** — In Community Hub, choose a game from **All games** or tap the game name on a post. The feed includes older posts with that game label. Copy the page URL to share the feed. **Share something** fills in the selected game. All Hub members can still see these posts. Search by title, game or author. Site admins can pin posts.
- **Personal shortcuts (v1.43.6)** — Bookmark posts and reviews for **Saved posts** and **Saved reviews**. Unsent Hub comments and thread replies stay in this browser until you send or discard them. Use **Newest comment**, tap a relative time for the exact time, choose **Mark unread** on an alert or **Copy summary** on a work order.
- **Game activity (v1.43.7)** — Open one of the three newest posts on the game’s **Overview**, or choose **View game feed**. Filter by **My posts** or use **Copy feed link** to share the feed without your personal filters. New comment mentions open the highlighted comment. A **New** badge marks other members’ comments since you last opened that post in this browser.
- **Review library (v1.43.7)** — **All Reviews** remembers your filters, sort, grouping and layout per game and account in this browser. **Reset filters** restores the defaults. Search text stays temporary. **Recently viewed** lists up to five reviews you still have access to. Open a review from the library and use `[` and `]` to move through the filtered list. The arrow keys still move within the department.
- **Reviewer requests (v1.43.9)** — Owners and leads can use **Request reviewer** on a review to choose an active commenter. The recipient gets an in-app notification unless they have disabled it. **Waiting on** clears after the requested person submits feedback, an official decision, manual removal, or replacement of the round. Requests do not change approval rights.
- **Feedback and links (v1.43.9)** — Signed-in commenters can react to individual feedback entries and replies. Tap your reaction to undo it. **Copy link** on a review, feedback entry, or idea opens that item for people who already have access. Use **Share** separately to grant access.
- **Idea voting (v1.43.9)** — In **Tickets & Ideas** or **My Ideas**, select **Most votes** or **Newest**. Each account gets one reversible vote per idea. An author with game-wide comment access can choose **Share for voting** to show the title and total to other game commenters. The ticket body, files, and replies keep their existing permissions. The author or game owner can stop sharing. Changing the title or ticket type withdraws the idea and clears previous votes.
- **Activity log (v1.43.9)** — Under **Admin & Sharing**, site admins see changes across games. Game owners see their own games. Filter by game or event to trace permission changes, share links, review requests, decisions and agent handoffs from this version onward. This is separate from **My activity**.
- **Review activity (v1.43.8)** — Under the bell’s **Notification settings**, enable **Show when I open reviews** to share your name and first open time with the game owner. This starts off. Turning it off erases past views. Signed-in commenters can react once per review, change their reaction or tap it again to remove it. Reactions leave approval and agent delivery unchanged.
- **My activity (v1.43.8)** — Revisit your feedback, redlines, replies, tickets, ideas, Hub posts and comments across games you can still access. Use the activity type selector to narrow the list.
- **Release notes (v1.43.8)** — Game owners can filter approvals by UTC date, select titles and copy a text update. **Create viewer link** makes the selected titles, approval dates, game name and optional thumbnails visible to anyone with that link for 30 days. Revoke links from this page. Links exclude private notes, files and feedback, and stop showing reviews that lose approval.
- **Browser errors (v1.43.8)** — Site administrators can group, inspect and resolve recurring reports under **Admin & Sharing → Logs → Browser errors**. A new report reopens a resolved group.
- **Notifications (v1.11.0):** a bell in the top bar with an unread count, updated live: mentions, replies, new reviews and rounds, friends' feedback on your games, and your feedback being sent to agents. Each person turns each kind on or off, or all notifications off, in the bell's settings.
- **Team collaboration, agent checkouts & MCP (v1.14.0):** flexible Role × Scope team permissions (`contributor`, `lead`, `co_owner` + `dept` scope, with plain-English role descriptions and Role Guide on the role assignment page), atomic `claims` checkouts for reviews, manually assigned tickets, and work orders (24h renewable leases, branch + optional GitHub PR links, exclusive file and folder reservations), claim-aware `/api/inbox?mine=1`, server-minted sequential `WO-###` (`POST /api/projects/{slug}/next-wo`), built-in Streamable HTTP MCP endpoint (`/mcp`), local stdio MCP server (`kit/tools/reviewstudio_mcp.py`), and team-mode `send_review.py`/`board.py` workflows.
- **MCP work queue** — Resume with `get_my_work`, discover with `list_available_work`, and reserve the next eligible item with `claim_next_work`. See the [queue walkthrough](backend/agent_guide.md#working-from-the-mcp-queue) for filters, conflict checks, handoffs and submission.
- **Checkouts and delivery (v1.15–v1.20.0)** — [Connect agents and integrate changes](kit/TEAM.md). Collaborators sign into one shared ReviewStudio server and sync the game repo through a shared Git remote (`--remote origin` / `REVIEW_STUDIO_REMOTE=origin` in `review_listener.py`, `team_git.py`, and the local MCP server). Submitted rounds include an inline Git diff preview; failed listener runs surface scrubbed error logs in **Review delivery** and **Checkouts**; listeners report their `.kit-origin` commit with a one-command `tools/update_kit.py` updater, plus one-click (or automatic) kit updates from Agent setup (v1.20.0); and `merge-next --prune` / `team_git.py cleanup` clean up merged branches and closed worktrees. Review answers and tickets retain the original submitter independently of checkout ownership.
- **Subject galleries (v1.13.0):** several views of one thing share a subject (caption `Trout fins > side` with `send_review.py`, or `"subjects"` in the upload metadata). The review shows one card per subject, with a cover, a count and a thumbnail strip; clicking opens just that subject full screen, one image at a time, with ← → and the filmstrip. Reviews without subjects look as before.
- **Sounds you can play (v1.12.1):** in a review with sounds, the players come first, each with a big play-from-the-start button, Loop and timestamped notes. A spectrogram or waveform picture named after its sound (`hit.png` or `hit_spectrogram.png` beside `hit.wav`) is folded into that sound's player behind a Graph button instead of filling the picture grid.
- **Mobile-friendly (v1.12.0):** every page works at phone width with no sideways scrolling: compact top bar, review rows and department cards that wrap, tables shown as cards, a full-width notification panel, and a full-screen redline editor with a scrolling tool row and swipe between pictures.

Proposed future features and their plans: [docs/upgrades/](docs/upgrades/README.md).

## Starter kit: the Claude game dev kit (`kit/`)

`kit/` holds the **Claude game dev kit**: a small virtual studio of Claude Code agents (producer, designer, engineers, artists, art director, sound, QA, code review), their skills, tools (Godot/Blender runners, review uploads, board, bug notes, resource lanes), game-repo templates and a Godot addon. ReviewStudio is its review site. It was built while making **Mend River**, a fishing game, which stays in the docs as the worked example.

It is a **starting place for your own custom instructions**, not a package to track. Make your own copy and change it:

```bash
bash kit/init.sh                      # copies kit/ to ~/claude-gamedev-kit (or: bash kit/init.sh <folder>)
bash ~/claude-gamedev-kit/tools/install.sh   # links its agents and skills into Claude Code
```

Windows: `powershell -ExecutionPolicy Bypass -File kit\init.ps1`, then `tools\install.ps1` in the copy.

- The copy is plain files you own, with a `.kit-origin` (where it came from, version or commit, date, file hashes). `init.sh` refuses to overwrite an existing folder unless you pass `--force`.
- Upstream updates never overwrite your copy. To see what changed upstream since you copied it, run the **newer** kit's `init.sh --diff ~/claude-gamedev-kit` (add `--full` for diffs): it lists files that are safe to take, files you both changed, and new and removed files, and changes nothing.
- No clone needed: an agent with only a hub's URL can fetch the kit from `GET /kit.tar.gz` (public) and run its `init.sh`; the agent guide's "Start here" section says how.
- Start with `kit/README.md` and `kit/SETUP.md`. Licences: `kit/LICENSE-NOTES.md` (MIT, no third-party files bundled).

## Quick Start

```bash
git clone https://github.com/ibrobertson/reviewstudio.git
cd reviewstudio
docker compose up -d --build
```

Open `http://localhost:8085` (or `http://<your-host>:8085`). On first launch, create the Owner account—this also generates your initial Agent API key (`REVIEW_STUDIO_API_KEY`).

Persistent data (SQLite database, uploaded media, and composited redline PNGs) is stored in `./data` by default.

### Updating a Self-Hosted Instance

Collaborators on a shared hub do **not** install or update ReviewStudio—they sign into the host's URL and refresh their local kit when needed (see [kit/TEAM.md](kit/TEAM.md#updating-your-local-kit-and-listener)). If you run your own ReviewStudio server:

```bash
cd reviewstudio
git pull --ff-only origin main
docker compose up -d --build
curl -s http://localhost:8085/api/health
```

Your `./data` volume (database, uploads, redlines, and backups) is preserved across rebuilds. Click **Back up now** on the admin Server Storage tab before major upgrades.

### Optional Environment Variables

(Legacy `REVIEW_HUB_*` variable names are also accepted as fallbacks.)

| Variable | Default | Purpose |
|---|---|---|
| `TZ` | `UTC` | Container timezone |
| `REVIEW_STUDIO_DATA` | `/data` | Path inside the container for SQLite DB & media |
| `REVIEW_STUDIO_PUBLIC_URL` | *(request URL)* | Base URL shown in `/api/agent-guide` (useful behind a reverse proxy) |
| `REVIEW_STUDIO_COOKIE_SECURE` | `auto` | Force `Secure` attribute on session cookies (`true` / `false` / `auto`) |
| `REVIEW_STUDIO_DEFAULT_QUOTA_MB` | `500` | Default per-game media storage quota in MB for creator-owned games (`0` = unlimited) |
| `REVIEW_STUDIO_MAX_FILE_MB` | `100` | Max single uploaded file size in MB |
| `REVIEW_STUDIO_TRUST_PROXY` | `auto` | Client IP for login rate limiting: `auto` uses the last `X-Forwarded-For` entry (set by Tailscale Funnel, Caddy, Nginx), `cloudflare` also trusts `CF-Connecting-IP`, `false` ignores proxy headers |
| `REVIEW_STUDIO_PLAIN_HTTP_PASSWORDS` | `allow` | `deny` refuses sign-in, setup and password changes over plain HTTP unless the direct peer is on a trusted network |
| `REVIEW_STUDIO_TRUSTED_NETWORKS` | *(localhost only)* | Comma-separated networks allowed to send passwords over plain HTTP with `deny`, e.g. `100.64.0.0/10` (Tailscale) and the Docker gateway range a same-host HTTPS proxy connects from |
| `REVIEW_STUDIO_BACKUP_DIR` | *(off)* | Folder for automatic backups (mount it outside the data folder) |
| `REVIEW_STUDIO_BACKUP_HOUR` | `3` | Local hour for the nightly backup |
| `REVIEW_STUDIO_BACKUP_KEEP_DAILY` / `_WEEKLY` | `7` / `4` | How many daily and weekly backups to keep |
| `REVIEW_STUDIO_COMMUNITY_QUOTA_MB` | *(per-game quota)* | Community Hub space per person (`0` = unlimited; the site admin is always unlimited) |
| `REVIEW_STUDIO_DEMO_MAX_MB` | `1024` | Largest unpacked size of a playable demo |
| `REVIEW_STUDIO_CORS_ORIGINS` | *(same-origin)* | Optional comma-separated CORS origins (leave unset for same-origin only) |

## Quick API Reference

Public (no key needed, no secrets): `/api/health`, the agent guide and the kit download. Everything else needs an Agent API key (`X-API-Key`) or a signed-in session.

| Method & Path | Purpose |
|---|---|
| `GET/POST /api/admin/backups` | Site Admin: backup status, or run a backup now |
| `GET/POST /api/community/posts`, `GET/PATCH/DELETE /api/community/posts/{id}` | Filter the feed with `game`, `q`, `kind` and `saved`. Create posts with multipart `metadata` + `files`, or `review_media_ids` |
| `GET /api/community/latest?game=River` | Up to three post summaries for the game label, newest first regardless of pins. Requires Hub membership. |
| `PUT /api/community/posts/{id}/flags/{flag}` | Set `bookmark` or site-admin `pin` with `{"enabled":true}`. Use false to clear |
| `PUT /api/reviews/{id}/bookmark` | Save a review to your account with `{"saved":true}`. Use false to clear |
| `POST /api/community/posts/{id}/comments`, `DELETE /api/community/comments/{cid}` | Community Hub comments |
| `GET /community-demo/{token}/{path}` | Sandboxed playable demo files |
| `GET /api/health` | Health check & version |
| `GET /api/agent-guide` | **Public.** Plain-Markdown entrypoint & API cheat sheet for any AI agent: Start here, endpoints, board payload (also `/agent-guide.md`) |
| `GET /kit.tar.gz` | **Public.** The starter kit (`kit/`) as a tarball with a `.kit-origin` (also `/api/kit.tar.gz`) |
| `GET /api/projects` | List projects and Needs-You counts |
| `POST /api/reviews` | Upload a review (multipart `metadata` JSON + `files` + `attachments`) |
| `GET /api/reviews/{id}` | Fetch full review detail, media, feedback history, redlines |
| `POST /api/reviews/{id}/feedback` | Submit answers, Pow Wow flags, general note, decision |
| `POST /api/reviews/{id}/redlines` | Save image/video-frame/3D-snapshot vector redline (server composites PNG with color/size/circle support) or video/audio timestamp comments |
| `PUT /api/reviews/{id}/redlines/{rid}` | Edit an existing redline and re-composite its PNG |
| `POST /api/projects/{slug}/board` | Publish studio board JSON (`board.py`), roadmap HTML, and attention items; reconciles resolved work orders and Pow Wows |
| `GET /api/inbox?project=<slug>` | Fetch all uncollected feedback (deduplicated per review), redlines, decisions, and tickets |
| `POST /api/inbox/ack` | Mark collected inbox items as picked up by an agent |
| `POST /api/tickets` | File a ticket. Producers can only report a specific issue outside their contributor departments, with a registered `area`, `title` and `details`. Denied checkouts create no tickets. |
| `GET /api/tickets/{id}/assignees` | List eligible people and producer keys for a human lead or owner |
| `POST /api/tickets/{id}/assign` | A signed-in human lead or owner assigns a ticket with `user_id` and optionally `key_id`. Omitting the key keeps the assignment human-only. |
| `PATCH /api/tickets/{id}` / `DELETE /api/tickets/{id}` | Edit ticket priority/status/details or delete a ticket |
| `GET /api/events` | Server-Sent Events stream for live UI/agent updates |
| `POST /api/auth/setup` / `login` / `logout` | First-run Owner setup (also creates initial Agent API key), cookie login & logout |
| `POST /api/auth/share-session` | Redeem a scoped Share Link token (`/?share=<token>`) into an `HttpOnly` guest cookie |
| `GET/POST/PATCH/DELETE /api/admin/users` | Site Admin user management, per-user Creator toggle (`can_create_projects`) & grants |
| `GET /api/admin/projects` | Site Admin server-wide storage & per-game quota overview |
| `POST/PATCH/DELETE /api/projects[/{slug}]` | Create/edit/delete games (private until shared; owner or Site Admin) |
| `GET/POST/DELETE /api/admin/shares` | Project-owner scoped Share Link management (`viewer` or advisory `commenter`) |
| `GET/POST/DELETE /api/admin/api-keys` | Per-user Agent API key management (optionally locked to one owned game) |
| `POST /api/reviews/{id}/feedback/{fid}/forward` | Project owner forwards a friend's advisory feedback into `/api/inbox` (same for `/redlines/{rid}/forward`) |

## Development checks

```bash
cd backend && python3 test_multi_creator.py && python3 test_password_change.py && python3 test_starter_kit.py
python3 scripts/scrub_check.py    # fails on private details (home paths, IPs, emails, quoted names...) in kit/
```

`scrub_check.py` also reads an optional, git-ignored `scripts/scrub-denylist.local.txt` (one regex per line) for names that must not appear but shouldn't be published in the script either.

## Legacy Migration

Import existing static `~/Review/<project>/` directories:

```bash
python3 migrate_legacy.py ~/Review/my-game --hub http://localhost:8085 --game "My Game"
```

## License

MIT — see [LICENSE](LICENSE).
