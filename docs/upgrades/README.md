# ReviewStudio: suggestions and roadmap

Status: **proposals, nothing here is agreed or started** (written 2026-12-12, against v1.4.0). Each item says what it is, why it's worth doing, and a rough size: **S** = an hour or two, **M** = a day, **L** = several days. Items with their own written plan link to it.

Ground rules every item keeps to: self-hosted, no subscriptions, no outside services unless the item says so and it's optional, SQLite and one container.

## At a glance

| When | Item | Area | Size |
|---|---|---|---|
| Done (v1.5.0) | [1. Automatic backups with retention](#1-automatic-backups-with-retention) | Operations | S |
| Done (v1.5.0) | [2. Login security, phase 1](#2-login-security) | Security | S |
| Done (v1.8.0) | [3. Signed-in devices and key hygiene](#3-signed-in-devices-and-key-hygiene) | Security | S |
| Done (v1.10.0) | [4. Conversation on feedback](#4-conversation-on-feedback) | Friends | M |
| Done (v1.11.0) | [5. In-app notifications](#5-in-app-notifications) | Friends | M |
| Next (near term) | [2. Login security, phase 2: passkeys and invite links](#2-login-security) | Security | L |
| Done (v1.6.0) | Community Hub: shared feed of screens, videos, links and playable web demos, with comments | Friends | M |
| Next | [6. Playable web builds](#6-playable-web-builds) in reviews (demos already play in the Community Hub) | Reviewing | S |
| Done (v1.12.0) | [7. Mobile-friendly website](#7-mobile-friendly-website) | Reviewing | M |
| Done (v1.14.0) | [8. ReviewStudio MCP server for agents](#8-reviewstudio-mcp-server-for-agents) | Agents | M |
| Later | [9. Asset history timeline](#9-asset-history-timeline) | Reviewing | M |
| Next | [10. Tests in CI and published images](#10-tests-in-ci-and-published-images) | Operations | S |
| Next | [11. Activity log](#11-activity-log) | Security | S |
| Done (v1.9.0) | [21. Faster loading for friends abroad](#21-faster-loading-for-friends-abroad) | Operations | S |
| Done (v1.43.8) | [22. Error reports from browsers](#22-error-reports-from-browsers) | Operations | S |
| Done (v1.43.5) | [23. Name suggestions for @mentions](#23-name-suggestions-for-mentions) | Friends | S |
| Done (v1.43.6) | Community Hub game feeds, search, pins, private bookmarks and browser drafts | Friends | S |
| Done (v1.43.7) | Game activity preview, comment links and highlights, recently viewed reviews and saved filters | Friends | S |
| Done (v1.43.8) | Personal activity history across accessible games | Friends | S |
| Next | [24. Download or delete your own data](#24-download-or-delete-your-own-data) | Security | M |
| Later | [25. Search for everyone](#25-search-for-everyone) | Reviewing | M |
| Done (v1.43.8) | [26. "Seen by" on reviews](#26-seen-by-on-reviews) | Friends | S |
| Done (v1.14.0–v1.18.6) | [27. Team collaboration & agent checkouts](team-collaboration.md) | Teams & Agents | L |
| Done (v1.19.0) | [29. Listener failure logs and status details in the UI](#29-listener-failure-logs-and-status-details-in-the-ui) | Teams & Agents | S |
| Done (v1.19.0) | [30. Listener version check and one-command kit updater](#30-listener-version-check-and-one-command-kit-updater) | Teams & Agents | S |
| Done (v1.19.0) | [28. Inline Git diff preview on submitted rounds](#28-inline-git-diff-preview-on-submitted-rounds) | Reviewing | M |
| Done (v1.20.0) | [35. One-click kit updates for remote listeners](#35-one-click-kit-updates-for-remote-listeners) | Teams & Agents | M |
| Done (v1.21.0) | [36. Animated 3D models and a slow turntable](#36-animated-3d-models-and-a-slow-turntable) | Reviewing | S |
| Done (v1.19.0) | [31. Worktree and merged-branch cleanup](#31-worktree-and-merged-branch-cleanup) | Teams & Agents | S |
| Later | [32. Automatic media and screenshot attachment from listeners](#32-automatic-media-and-screenshot-attachment-from-listeners) | Teams & Agents | M |
| Next | [33. Reviewer assignment and co-owner approval rules](#33-reviewer-assignment-and-co-owner-approval-rules) | Teams & Agents | S |
| Done (v1.22.0) | [34. "Since your last visit" async catch-up strip](#34-since-your-last-visit-async-catch-up-strip) | Friends | S |
| Later | [12. Feedback reactions and idea voting](#12-friend-voting-and-reactions) (Hub and review reactions complete) | Friends | M |
| Later | [13. Blind A/B comparisons](#13-blind-ab-comparisons) | Reviewing | M |
| Later | [14. Review checklists from the art bible](#14-review-checklists-from-the-art-bible) | Reviewing | M |
| Later | [15. Storage housekeeping](#15-storage-housekeeping) | Operations | M |
| Later | [16. Push notifications off-site](#16-push-notifications-off-site) | Friends | M |
| Later | [17. Agent presence and work status](#17-agent-presence-and-work-status) | Agents | M |
| Later | [18. Studio stats](#18-studio-stats) | Production | M |
| Done (v1.43.8) | [19. Release notes from approved reviews](#19-release-notes-from-approved-reviews) | Production | S |
| Later | [20. Stricter browser security headers](#20-stricter-browser-security-headers) | Security | S |

"Now" items are cheap and either protect data or remove a daily annoyance. "Next" items are the biggest gains for a game studio with friends reviewing. "Later" items are nice-to-haves to revisit once friends are using the site regularly.

---

## Security and accounts

### 1. Automatic backups with retention
**Now · S.** Backups are a manual `tar` of the whole data folder before each deploy (about 350 MB each, already 1.1 GB for three). Add a built-in nightly backup: SQLite's online backup API for the database (safe while running) plus a hard-linked or incremental copy of `uploads/`, `redlines/` and `tickets/`, keeping for example 7 daily and 4 weekly copies. Setting `REVIEW_STUDIO_BACKUP_DIR`; a "Back up now" button and last-backup time on the admin page; a `/api/admin/backup` endpoint deploy scripts can call. **Why:** a bad deploy or a corrupted database is the only way to lose friends' feedback, and today it relies on remembering.

### 2. Login security
**Now (phase 1, S) · Next (phase 2, L).** Full plan: [login-security.md](login-security.md). Phase 1: Argon2id, 15-character minimum, breached-password list, per-account lockout, no passwords over plain HTTP. Phase 2: passkeys, passkey-only accounts with recovery codes, invite and reset links instead of admin-typed passwords.

### 3. Signed-in devices and key hygiene
**Done in v1.8.0**, without the rough location: the address is stored but not shown, since a raw IP means little and a location lookup would need a downloaded database. **Now · S.** A "Signed-in devices" list in the account menu (browser, rough location from IP, last active) with **Sign out** per device and **Sign out everywhere**; the `sessions` table already has what's needed. For agent API keys: show last used (already stored), add optional expiry, and warn about keys unused for 60 days. **Why:** with the site on the internet, a lost laptop or leaked key should be one click to cut off.

### 11. Activity log
**Next · S.** An append-only log of security-relevant events: logins and failures, password changes, grants and share links created or removed, forwards to agents, API keys created or deleted, project deletions. Visible to the site admin, and to game owners for their own games. **Why:** answers "who gave Carol access?" and "when did this get sent to the agent?" without guessing.

### 20. Stricter browser security headers
**Later · S.** The app sets `nosniff`, `X-Frame-Options` and `Referrer-Policy`. Add a Content-Security-Policy (same-origin scripts, `blob:`/`data:` images for redlines, the 3D viewer's needs), and `Strict-Transport-Security` when served over HTTPS. **Why:** limits the damage if a malicious upload or markdown ever slips script into the page.

## Friends and collaboration

### 4. Conversation on feedback
**Done in v1.10.0** (no @name autocomplete yet; mentions are stored for item 5). **Now · M.** Friends' feedback, redlines and ideas are one-way today: the owner can forward them but can't answer. Add replies under any feedback entry, redline or idea (owner and the author, plus anyone with commenter access), with `@name` mentions. Agents can post replies through the API too ("fixed in round 4"). Replies never go to the agent inbox unless the owner forwards them. **Why:** friends see their input was heard, and "what did you mean by this?" doesn't need a separate chat.

### 5. In-app notifications
**Done in v1.11.0**, with per-person on/off settings for each kind. **Now · M.** A bell with unread counts, fed by the existing SSE events: new reviews on games shared with you, replies and mentions, your idea was sent to the agent, a review you commented on got a new round. Per-user settings for what to show. **Why:** friends currently have to check each game to see what's new.

### 12. Friend voting and reactions

**Review reactions in 1.43.8** extend the Hub choices to individual review rounds. Reactions on feedback, voting on ideas and forwarding vote counts remain open.
**Community Hub reactions shipped separately in 1.43.5.** Each member can leave one reaction per post or comment, change it, or tap the same reaction to remove it. Other members see totals. This does not affect review decisions, approval or work order priority.

**Game feeds and shortcuts in 1.43.6.** Game feeds use existing Hub post labels and keep the same audience. Search by title, game or author, jump to the newest comment and bookmark posts or reviews privately. Site admins can pin posts. This browser saves comment and reply drafts per account. The bell stays clear of the sidebar and lets you mark one alert unread. Tap a relative time to see the exact time or copy a work order summary from its card.

**Later · M.** Thumbs-up or emoji reactions on reviews, feedback and ideas; ideas sorted by votes in the triage queue, with the vote count passed to the agent when forwarded. **Why:** a cheap way for several friends to agree without each writing the same comment.

### 16. Push notifications off-site
**Later · M.** Browser push so a phone buzzes for a mention or a new review. **Note:** Web Push goes through the browser maker's push service (Google's for Chrome, Apple's for Safari), so it is an outside service even though it's free and needs no account. Keep it opt-in per user; item 5 covers everything in-app without it. iPhones only allow web push for a site added to the home screen as an app, which item 7 no longer includes, so on iPhones this would need that part back.

## Reviewing

### 6. Playable web builds
**Update v1.6.0:** the Community Hub already unpacks and plays HTML5/Godot web demos in a sandbox (`backend/community.py`). What's left is accepting the same zip as a review item, with timestamped notes. Sandboxed demos can't use IndexedDB, so Godot save data doesn't persist between visits.
**Next · M.** Let an agent upload a Godot web export (a zip with `index.html`, `.wasm`, `.pck`) as a review item; the hub unpacks it and runs it in a sandboxed frame with the headers Godot's threaded export needs (`Cross-Origin-Opener-Policy` and `Cross-Origin-Embedder-Policy`, on that path only). Friends play the build and leave timestamped notes and screenshots as redlines. **Why:** for a game, feel is the thing screenshots and clips can't show, and friends shouldn't need to install anything. Quota rules already cover the size.

### 7. Mobile-friendly website
**Done in v1.12.0.** Checked at 375 and 414 px with `scripts/seed_demo.py` and `scripts/mobile_shots.py` (headless Chrome, flags anything wider than the screen). Drawing with a finger already worked (pointer events); swipe between pictures works in the redline editor with Pan picked. **Was Next · M.** Changed 2026-12-12: no installable app (no manifest, service worker or offline copies) and no separate mobile site: the one website rearranges itself to work well on a phone (responsive). Every page usable at phone width: sidebar, top bar, review page, Needs You, Ideas, Community Hub and admin pages with no sideways scrolling or cut-off buttons; touch-sized buttons and answer choices; swipe between media in a review; redlines drawn with a finger; tables (Ideas, keys, users) shown as cards on narrow screens. Check each page at 375 px and 414 px wide. **Why:** a lot of reviewing happens away from the desk, on phones and tablets.

### 9. Asset history timeline
**Moved to Later (2026-12-20):** the director judged it a large change that could break existing views.
**Next · M.** One page per asset or thread showing every round in order (thumbnails, decision, key feedback) with a scrubber to compare any two rounds; the side-by-side compare already exists for neighbours. **Why:** "how did the trout get here, and why?" in one view, useful for the user and for agents picking up old work.

### 13. Blind A/B comparisons
**Later · M.** An agent uploads two or more variants; friends see them in random order without labels and pick one, with an optional reason. Results go to the agent as a tally. **Why:** removes "the newer one must be better" bias when choosing between looks or tunings.

### 14. Review checklists from the art bible
**Later · M.** A game can attach a checklist to a review type (for example from the game's `STYLE.md` or `ART-CHECKLIST.md`), shown as tick boxes next to the media; unticked items go to the agent as specific failures. **Why:** turns "doesn't look right" into the exact rule that failed, which agents act on far better.

## Agents

### 8. ReviewStudio MCP server for agents
**Done in v1.14.0** (both built-in Streamable HTTP `/mcp` and the local stdio server `kit/tools/reviewstudio_mcp.py`, expanded with work-queue and `--remote` worktree tools through v1.18.5). **Was Next · M.** A small MCP server (shipped in this repo, run next to the agent) wrapping the API as tools: `create_review`, `get_inbox`, `ack_inbox`, `get_review`, `file_ticket`, `reply`, `wait_for_feedback`. It reads the API key from the environment. **Why:** agents stop hand-writing `curl` and multipart uploads from `/api/agent-guide`, fewer failed uploads, and any MCP-capable agent works out of the box.

### 17. Agent presence and work status
**Later · M.** Agents post a short status ("artist: building trout v3, about 20 min") that shows on the board and expires on its own. **Why:** the human and friends can see what's in progress and avoid reviewing something that's about to be replaced.

## Production

### 18. Studio stats
**Later · M.** Per game: time from review posted to answered, rounds per asset before approval, open Pow Wows, ideas forwarded vs. dropped, storage over time. **Why:** shows where the studio is waiting on the human, which is usually the bottleneck.

### 19. Release notes from approved reviews

**Done in 1.43.8.** The owner selects approved reviews by date, then copies the titles and dates or creates a revocable 30-day viewer link. Thumbnails are optional. The original proposal follows.
**Later · S.** Generate a "what's new" page for a game from reviews approved between two dates or milestones, with thumbnails, to share with friends via a viewer link. **Why:** keeps friends interested between playtests at almost no cost.

## Operations

### 10. Tests in CI and published images
**Next · S.** A GitHub Actions workflow (free for public repos) that builds the image and runs `test_multi_creator.py` and `test_password_change.py` on every push, and publishes tagged versions to GitHub's container registry. Deploying then becomes "pull image vX" instead of building on the host. **Why:** catches breakage before it reaches friends, and faster, repeatable deploys.

### 15. Storage housekeeping
**Later · M.** Archive old rounds of approved assets (keep thumbnails and the final round, move full media to a cold folder or delete after N months, per game), transcode large uploaded videos to a review-size copy, and run SQLite `VACUUM` with the nightly backup. Show what would be freed before doing it. **Why:** media is most of the 400 MB today and grows with every round.

### 21. Faster loading for friends abroad
**Done in v1.9.0.** Main JavaScript download 1.5 MB to 133 KB gzipped; 3D viewer split out (297 KB gzipped, on demand). **Next · S.** Added 2026-12-12: friends in the UK and Sweden find the site slow over Funnel. Waits until the release in progress is out. Three changes: compress responses with gzip (the 1.5 MB JavaScript bundle drops to about 420 KB); send `Cache-Control: public, max-age=31536000, immutable` on `/assets` (file names are content-hashed) and sensible caching on media and thumbnails, which are `no-cache` or uncached today; and load `@google/model-viewer` only when a 3D model is shown instead of in the main bundle. Measure page load from outside the tailnet before and after. A CDN or a server in Europe is out of scope here and would need its own decision. **Why:** every page load crosses the Atlantic, so cutting the bytes and repeat downloads is the cheapest fix.

## Added 2026-12-12

### 22. Error reports from browsers

**Done in 1.43.8.** Browser reports already reached the local diagnostic log. The new tab groups them and lets an administrator mark occurrences resolved. The implementation retains the diagnostic log’s 14-day and 50,000-row limits and excludes free-form messages, page content and stacks. The original proposal follows.
**Next · S.** When the page breaks in someone's browser (a script error, a failed load, a crash in a view), send a short report to the hub: the error message and stack, the page, the browser and screen size, the version, and who was signed in. Stored on the server, never sent anywhere else, grouped by message with a count, shown to the site admin on the admin page with **Mark fixed**. Rate-limited per browser, kept 30 days, no screenshots or page contents. **Why:** problems on friends' phones and browsers abroad are otherwise invisible; this pairs with the mobile work in item 7.

### 23. Name suggestions for @mentions
**Implemented.** Type `@` in a reply, Community Hub title, description or comment to find a person by name or username. Tap a suggestion or use the arrow keys and Enter. Escape dismisses the list. For replies, the server uses the same audience for suggestions and delivery. Only signed-in people can request suggestions. Hub suggestions include other active accounts across the site.

Hub mentions open the post from the notification bell. Editing a post or comment alerts only newly mentioned accounts. Repeating a name within one post or comment produces one alert. Mentioning yourself, a muted recipient or an unknown username sends no alert. Upgrading preserves old text without sending alerts for it.

**Community and quality of life in 1.43.5**

- The bell filters by All, Unread or Mentions before loading each page. The badge always counts all unread notifications.
- Reply inserts the author's handle into the current draft. You can change it before posting.
- Comment authors can edit their own words. Edited comments keep their reactions and show an Edited label. A stale edit leaves the newer comment intact.
- Copy link opens the selected Hub post, including after sign-in. The link contains no project name or access token and grants no new permissions.

### 24. Download or delete your own data
**Next · M.** In the account menu: **Download my data** (a zip of your account details, feedback, redlines, replies, ideas, Community Hub posts and comments with their files, and your notification settings, as JSON plus the files), and **Delete my account** (asks for your password; removes your account, sessions, notifications and Community Hub posts; your feedback, redlines, replies and ideas on others' games stay but show "Deleted user", so creators' history and agents' records still make sense). The site admin sees deleted accounts in the users list. **Why:** friends in the UK and Sweden have these rights under UK GDPR and the EU GDPR, and it's good practice for anyone.

### 25. Search for everyone
**Later · M.** The ⌘K search is for game owners only. Open it to everyone signed in, searching only what they can see: review titles and notes, feedback, redlines' comments, replies, ideas and Community Hub posts, with results grouped by kind and linked to the item. SQLite full-text search (FTS5), no outside service. **Why:** friends on several games can't find "that comment about the bank" today.

### 26. "Seen by" on reviews

**Done in 1.43.8.** Sharing first opens is opt-in for signed-in people. The owner can see participants who retain access. Disabling the setting deletes recorded views. The original proposal follows.
**Later · S.** Record when each signed-in person first opens a review (not guests on share links, not agents) and show the game's owner a "Seen by" row with names and times. Each person can turn off being shown in their notification settings. **Why:** tells you who has looked and who to nudge, without asking in chat.

## Added 2026-12-15

### 27. Team collaboration & agent checkouts
**Done in v1.14.0–v1.18.6** (core roles/claims/MCP in v1.14.0; automatic listener dispatch in v1.17.0–v1.18.0; opt-in `--remote` Git sync, multi-machine tests, and in-app collaborator guide in v1.18.5–v1.18.6). **Was Next · L.** Full plan: [team-collaboration.md](team-collaboration.md). Let 2–6 people run their own AI agents on the same game without overlap: flexible Role × Scope permissions (`contributor`, `lead`, `co_owner` + `dept` scope, with plain-English role descriptions on the assignment page), an atomic `claims` checkout system for Reviews, Tickets, and Work Orders (24h renewable leases, branch + optional GitHub PR links, non-blocking path-overlap warnings), claim-aware `/api/inbox?mine=1`, server-minted `WO-###` numbers, and matching `kit/` branch/PR workflow updates. **Why:** lets friends co-build a game with parallel agents without stealing inbox items, duplicating work orders, or colliding on `main`.

## Added 2026-12-19

### 28. Inline Git diff preview on submitted rounds
**Done in v1.19.0.** **Was Now · M.** When `review_listener.py` or `team_git.py submit` publishes a follow-up commit, attach a size-capped `diffstat` and unified diff of the reserved-path changes and render it cleanly inside the review page. **Why:** reviewers can inspect and approve small agent code or config fixes directly in the browser or on mobile without switching over to GitHub.

### 29. Listener failure logs and status details in the UI
**Done in v1.19.0.** **Was Now · S.** Have `review_listener.py` send a short, scrubbed error summary (failure reason such as an unreserved file edit or diverged branch, plus the last ~30 lines of stderr, never secrets or raw env) on `failed` delivery receipts, and display it in **Review delivery** and **Team activity**. **Why:** when a teammate's background listener fails on another machine, seeing why right in the UI avoids hunting through terminal logs over chat.

### 30. Listener version check and one-command kit updater
**Done in v1.19.0.** **Was Now · S.** Have `review_listener.py` report its `.kit-origin` commit when polling so **Agent setup → Review delivery** shows an **Update available** badge whenever a collaborator's local tools lag behind the studio's `REVIEW_STUDIO_KIT_COMMIT`, paired with a `tools/update_kit.py` helper that refreshes `tools/` safely without touching custom kit files. **Why:** keeps distributed teammates' listeners in sync with server updates in one step.

### 31. Worktree and merged-branch cleanup
**Done in v1.19.0.** **Was Now · S.** Add an optional `--prune` flag to `team_git.py --remote <name> merge-next` that deletes the merged remote `studio/claim-*` branch after `main` is pushed, plus a `team_git.py cleanup` command that safely removes clean local worktrees and branches whose checkouts are already completed or released. **Why:** prevents stale `*-claim-*` worktrees and remote branches from piling up during active multi-agent sessions.

### 32. Automatic media and screenshot attachment from listeners
**Moved to Later (2026-12-20):** the director judged it a large change that could break existing flows. **Was Next · M.** Support a convention output folder (such as `.reviewstudio-out/` inside the worktree) or an optional post-edit capture hook so `review_listener.py` can attach fresh renders, screenshots, audio files, or clips when submitting a follow-up review round instead of text-only rounds. **Why:** visual and audio fixes often need fresh renders to judge, so reviewers shouldn't have to ask for screenshots manually after an automated run.

### 33. Reviewer assignment and co-owner approval rules
**Next, approved by the director 2026-12-20, not started.** Decisions needed before building: who can set "Waiting on" (owner/leads only, or anyone on the team); whether self-approval of your own agent's work is blocked or only warned; which departments, if any, need two co-owner approvals. **Original plan:** **S.** Add a lightweight **"Waiting on @user"** reviewer assignment pill on reviews, plus optional per-game approval rules (such as preventing self-approval of your own agent's submission, or requiring two co-owner approvals on chosen departments). **Why:** makes it obvious whose court each review is in across timezones and keeps co-owners aligned on big changes.

### 34. "Since your last visit" async catch-up strip
**Done in v1.22.0.** **S.** A strip at the top of a game's home page (Needs You, or All Reviews for people outside the team) lists what changed since your last visit: new reviews waiting, feedback from other people, jobs handed to you, finished checkouts, new tickets and failed agent runs. A 30-minute gap starts a new visit; ✕ hides it until something new happens. Agents and guest links get nothing. Merged work shows as finished checkouts (there is no separate merge record). **Original plan:** **S.** Show a compact summary banner at the top of a game for changes since your last visit: new reviews waiting, commits merged to `main`, handoffs assigned to you, and failed listener runs (optionally paired with off-site webhook digests under item 16). **Why:** makes cross-timezone collaboration effortless when teammates and agents ship work overnight.

## Added 2026-12-20

### 35. One-click kit updates for remote listeners
**Done in v1.20.0.** **M.** Remote collaborators only learned about kit updates from a banner on one page, then had to run a command and restart the listener, and the updater skipped skills and rules by default. Now: a **Kit update** badge in the header (for any listener of mine that's behind, or a kit I downloaded while signed in), an **Update kit** button in Agent setup that the listener carries out while idle (update unedited files, keep edited ones, relink skills, restart), an optional per-listener **automatic** setting (off by default, offered once per server commit, not retried after a failure), and the result listed on the page. `update_kit.py` now updates every unedited file by default (`--tools-only` keeps the old behaviour). Not yet tried on a Windows listener.

### 36. Animated 3D models and a slow turntable
**Done in v1.21.0.** **S.** The 3D viewer showed animated GLBs frozen in their rest pose, and its Spin button turned models fast. Now animation clips in a GLB play on their own, with Play/Pause, restart and a clip list when there are several; the turntable is an **Auto-rotate** checkbox, on by default and remembered per browser, turning 12° a second and resuming 2.5 s after the reviewer drags. Community Hub models also play their animations and turn at the slower speed.
