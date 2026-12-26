# Roadmap and Production

ReviewStudio stores the plan as project records and the background material as versioned Markdown. Git continues to hold the game implementation. Production and Roadmap share a single database snapshot. Existing projects start with empty roadmap tables. Startup does not read a game repository, import a board, create a checkout, or change a status owner.

## How the records fit together

| Record | Identity within a game | What it means |
|---|---|---|
| Milestone | M1 | An outcome and its own exit decision |
| Feature | F-001 | One capability with a stable ID and title across milestones |
| Feature target | F-001 in M1 | The outcome, checks and acceptance for that particular milestone |
| Work order link | F-001 in M1 and WO-338 | The work contributes to that target |
| Dependency | WO-338 waits for WO-377 | The waiting order is the parent in Production. Its prerequisite appears beneath it |
| Document | A stable key such as design/casting | A brief, specification, art direction or other Markdown document with an edition history |
| Decision | Target, revision and decision version | A human decision with a timestamp and supporting evidence |

For example, M1 could require casting at a fixed distance and M2 could require accurate casting in wind. Both can use F-001. Link WO-338 to the M1 target first. If the same fix also supports M2, link that WO again to the M2 target. The team still has one work order, one review history and at most one active checkout for that WO. Changing M2's criteria leaves M1's acceptance intact. Count distinct WO numbers when aggregating work across targets.

A prerequisite is a separate relationship. WO-338 and WO-341 can both wait for WO-377. A confirmed link in the opposite direction that would produce a cycle is rejected. Removing or resolving a blocker leaves the WO and its checkout alone. Proposed links do not drive the official plan.

## Using the plan

Open **Production → Dependencies** to follow a waiting order down to its prerequisites. Search for a shared WO to see each parent. Expand a card for the review, brief when available, checkout details and technical findings. Leads and owners can use **Roadmap links and blockers** to change feature assignments and add or resolve prerequisites. The dependency graph and the production stage are separate. Recording a link leaves the stage, active checkout and its reservations intact.

In **Roadmap & Board**, expand a milestone and feature to inspect its criteria, decision evidence and orders. Proposed links stay outside confirmed totals. A lead or owner can confirm scope. Only the signed-in game owner can record acceptance. **View dependencies** follows a blocker into Production. Use the return button to reopen the feature. **Department board** retains the published backlogs, tickets and previous Markdown roadmap.

### Managing the roadmap

Expand a feature to see its outcome, checks, blocking orders, reviews awaiting feedback and current decision. **New work order** starts a brief with that feature and milestone selected. The author can change the selection before creation.

- Leads and owners can use **Edit feature** or **Edit milestone**. The ID and title stay fixed. Revising one target keeps its other milestones intact. The new revision has its own decision. Use **History** to read earlier criteria, owner decisions and evidence.
- Use **Assign** in Unassigned to link a work order. Under a feature, **Manage links** offers **Move**, **Also link** and **Remove link**. Move replaces the selected link in one transaction. Also link keeps the current links. Removing the last confirmed link returns the order to Unassigned. These actions preserve checkout, review, dependencies, and stage.
- The game owner can add evidence for each criterion when making a decision. A review decision and a milestone decision remain independent.

| Operation | Route under `/api/projects/{slug}/roadmap` | MCP |
|---|---|---|
| Read all revisions and decisions for one target | GET /history with `item_id` and `milestone_id` | HTTP only |
| Read the plan, including proposed and inactive records with their versions | GET, optionally with `?include_production=true` | `get_roadmap` |
| Apply up to 500 item, priority, assignment or dependency changes atomically | POST with a `changes` array | `update_roadmap` |
| Record one decision with evidence for a confirmed revision | POST `/decisions` | Browser only |

To move work through the API, submit the source link as `removed` and the destination as `confirmed` in the same batch. Send each link’s own `expected_version` (even for previously removed links) and the selected feature’s `expected_revision`. For scope edits include `expected_decision_version` from the item. A stale version rolls back the batch. Read the latest plan before trying again.

For MCP, supply `project` with the game slug. Read `get_production_snapshot` with `include_done` to include completed orders. Creating and revising milestones, feature criteria and current priority is available through the API and MCP. The UI supports milestone and feature creation, confirmation, linking and owner decisions.

The plan includes `coverage.all`, `coverage.assigned` and `coverage.unassigned` (WO IDs). Each milestone and feature target includes `work_orders` with the distinct total, done and open counts from Production. Only the done stage counts as complete. The totals omit untracked references. A WO without a confirmed link to an active confirmed target remains under **Unassigned**, even if it is done. Open it in Production to check its links. Completed orders are collapsed under each feature.

Set `supporting: true` on a feature target for supporting work. Omit the field on edits to preserve its role. Supporting work contributes to WO totals and appears separately from the required feature count. Completing orders never accepts a feature or milestone. An older board publication cannot populate or overwrite these relationships.

Run `python test_planning.py` in `backend` to verify access, retries, rollback, per-milestone acceptance and concurrent claims.

## Reading the database

Every read must be scoped to an authorized project. These views are internal database queries. Callers must check access before exposing results.

| View | Result |
|---|---|
| roadmap_current_priority | The latest focus and current milestone, independently of which milestone a team is working toward |
| roadmap_current | Latest revision and decision of each target, including proposals and retired targets |
| roadmap_checks | One row per criterion in the current revision and its latest decision evidence, if supplied |
| roadmap_progress | Confirmed feature count, accepted feature count and separate milestone decision |
| roadmap_confirmed_orders | Explicit work orders for each confirmed feature and milestone pair |
| roadmap_active_blockers | Confirmed dependencies, directed from waiting WO to prerequisite WO |
| studio_current_documents | Latest title, Markdown body, author, revision and approval status |

A milestone uses its own ID as its target. A feature uses the pair of feature ID and milestone ID. The progress view counts each confirmed pair once. An empty denominator carries no completion percentage. A finished WO or approved review never grants feature or milestone acceptance.

### Document Library

Open **Documents** for a game. Search the current text, title, ID or linked records, filter by category or decision, and open an edition to see its Markdown, links and decision notes. Use **Edit document** to publish a complete replacement edition. **Review edition** records the game owner's decision and evidence. The edition picker preserves earlier text and links.

Under `/api/projects/{game}/documents`, GET lists metadata (offset and limit, up to 200), GET `/detail?document_id=…` reads one document with optional revision, POST appends an edition and POST `/decisions` records a browser decision. MCP exposes `list_documents`, `get_document` and `save_document`. Both clients require contributor access to this game and the same edition and decision versions on edits. For initial imports only, a lead can supply the original Git commit as `source_commit` and the relative path as the ID. The event stores the supplied commit. Verify it and compare the original with revision 1 after import. No automatic Git synchronization runs.

A feature link applies across its milestone targets. Attach a milestone ID explicitly for milestone-wide guidance. Production and producer briefings include references from the WO and its confirmed targets. These are reading references only. They never add to milestone scope, unblock dependencies or grant approval. Native and archived WO briefs remain separate.

Every save creates a new edition. For example, if the director says to keep the near bank shaded, the producer updates the lighting guide directly. Ask a new question only when the intended result still needs a creative choice.

| Saved by | What happens in 1.51 |
| --- | --- |
| Game director signed into the browser | Saving accepts the exact new edition in the same transaction. It can be reopened. |
| Producer paired to this game with a game-specific key | The edition is **In effect** (`published`). The library records the producer and computer as they were at save time. No owner decision is fabricated. |
| Other contributor or unpaired key, or an initial Git import | The edition is visible with `pending_approval`. |

An owner can record a subsequent decision on a published edition. A producer cannot approve on the human’s behalf. The producer is responsible for distinguishing settled instructions from a new creative choice. No chat transcript or linked review is required for a routine edit. Project permissions and existing work order, delivery and checkout rules still apply.

Earlier editions retain their text, authorship and decisions. The migration leaves historical statuses alone. Use the latest revision number when joining document links. A document may reference several features, milestones and work orders, or stand alone as a game-wide brief. Store Markdown verbatim and sanitize it when rendering. No approval can carry over to a different edition.

## Writing records

Use `backend/roadmap.py` and the existing authenticated actor. The internal command types are `Item`, `Priority`, `FeatureOrder`, `Dependency`, `Document` and `Decision`. The caller resolves the actor in the same transaction. The HTTP and MCP handlers in `backend/planning.py` use this service for plan changes.

```python
with db.get_conn(immediate=True) as conn:
    actor = resolve_actor(request, conn)
    result = roadmap.apply_change(conn, game, actor, command)
```

- Supply a fresh idempotency key for each intent and reuse it on retry. Stale writes and reuse of a key for different content fail. The change, event and retry receipt commit together.
- Start with expected version zero. To add F-001 to another milestone, supply its existing ID and title and the new milestone ID. That pair starts at version zero regardless of its version elsewhere. Omit an ID to allocate the next number within the game.
- Submit a full edition for a document, including its complete link lists. Give each decision the reviewed revision and its separate expected decision version. Optional evidence keys are the one-based check numbers for that revision.
- Project contributors can write document editions and submit new proposals. Lead and owner permissions allow plan changes. Only the signed-in game owner can decide a feature or milestone. This first version uses the same rule for document approval. Agent keys, including an owner's key, cannot decide.
- The latest check evidence, acceptance and priority are queryable independently. Changing the criteria starts a new revision. Reopening appends another decision to the same revision. Neither destroys previous evidence.

## Installation and verification

The application calls `roadmap.init_schema` after Production creates its tables. It applies numbered SQL files in one transaction, records the installed version and refuses an unsupported newer version. Retain applied migration files and add a new number for later schema changes. The SQLite backup includes these tables. Normal project deletion cascades through the project's records.

Run `python -m unittest -v test_roadmap` from `backend/`. The suite uses temporary databases and exercises a populated older installation, repeat startup, failure rollback, backup, project deletion, competing writers, authorization, scoped links, cycles, history and acceptance.

Before importing game content, verify a restorable backup and rehearse the import on a copy. Keep unknown links unconfirmed, distinguish work order IDs from department backlog IDs and preserve all work orders without feature assignments. Compare the imported counts, checkouts, reviews and dependency directions before changing any project's configured source of truth.

## Phase 2 · Move work order authorship to ReviewStudio

The goal is to create and maintain a work order in ReviewStudio from the first proposal through completion. A producer should be able to plan a WO, revise its instructions and assign it without creating a Git file or a branch. A developer should be able to change the game without editing work order metadata in Git.

### Current trial for new implementation orders

Production → **New work order** saves one ready order with a versioned Markdown brief. Creation requires project lead or owner access. A producer uses the permissions of its key owner. Creation leaves the order available for checkout. The order's own `source=reviewstudio` takes precedence over the game's legacy status setting. Existing files and work orders stay in place.

| MCP operation | HTTP route under `/api/projects/{project}/work-orders` |
|---|---|
| `create_work_order` | POST to the collection with `title`, `dept`, `milestone_id`, `feature_id`, `brief_md` and `idempotency_key` |
| `get_work_order` | GET `/{wo}` with optional `?revision=1` |
| `edit_work_order` | PATCH `/{wo}` with `brief_md`, `expected_revision` and `idempotency_key` |

Select a confirmed feature in a confirmed milestone for this game. Creation stores the order, brief and first link atomically. `get_work_order` returns the current confirmed `targets`. Use `update_roadmap` for additional links. Once ReviewStudio owns status and a confirmed feature exists, Git imports report a conflict for new orders and stage changes require an existing order. Existing legacy orders can still sync.

Each review records the current brief revision. During review and integration, editing is locked. A change request allows revision by an authorized author who holds the checkout. The kit verifies the approved commit against Git and reports the resulting integration commit to ReviewStudio. The server trusts the integrating lead's report. Use the matching kit for `merge-next` and configure the remote for shared games.

Run `backend/test_native_orders.py` for an isolated exercise with a temporary database and two clones. Historical import, project cutover and completion without Git for planning work remain separate steps.

### What belongs where

| Information | Authoritative source after migration |
|---|---|
| WO number, stable title, department, responsible role, stage and next action | The existing Production record for that project and WO |
| Goal, scope, instructions, acceptance criteria and required evidence | Versioned Markdown attached to the WO, with explicit links to the documents and checks it uses |
| Feature targets, dependencies, checkout holder, reservations, review rounds, feedback and decisions | ReviewStudio relationships and history |
| Code, game assets, test files, branches, commits and merge history | The game repository |
| Which implementation was reviewed and integrated | The review identifies the exact commit. Record the verified integration result against the same WO in ReviewStudio |

### Migration sequence

1. **Reconcile by ID.** Pin a full Production snapshot including completed orders and the corresponding source revisions. Match by project and WO number. Exclude the blank template. Report missing files, duplicate numbers, heading mismatches and review-only references. Never assign a new WO based on a similar title.
2. **Preserve the source.** Keep a lossless archival revision of each original Markdown file with its path and commit. Preserve unfamiliar headings and report links. Store missing fields as unknown. Do not infer historical approval from a completed order. Create a separate editable brief that references the existing WO. Keep live status and checkout data out of its editable content.
3. **Provide native authoring.** Allocate the number and insert the Production record and first brief revision in one retry-safe transaction. Reuse the existing counter, permissions and version checks. A retry must return the original WO. Editing the brief preserves its WO number, stable title and earlier review rounds. Pin a review to the brief revision it evaluated.
4. **Switch the writer per project.** Stage and compare the migrated records before switching. Track content ownership separately from `status_owner`, which only controls live status. Once ReviewStudio owns content, reject stale imports that would replace a title, assignment, brief, milestone link or gate. Ensure older board publications cannot recreate or override a migrated WO. Stop requiring the kit to write or sync WO files for that game. Keep any exported files read-only.
5. **Verify integration.** For implementation work, associate the checkout with the branch and reserved paths. Pin each submission to its commit. A later commit requires its own review. Verify the approved change reached the integration branch before recording completion. Preserve the director's separate feature and milestone decisions. Planning and other non-code work can use their recorded evidence without a dummy commit.

### Cutover checks

- Two producers creating orders concurrently receive distinct IDs. Repeating the same request creates one record. Numbers used only in Production, including finished orders, remain reserved.
- Compare WO IDs, titles, content, links, stages, active claims, review threads and unresolved feedback before and after migration. Verify the same shared blocker resolves to one WO and one checkout.
- Rehearse a retry, an out-of-date kit upload and a restore on a copy. Keep existing files intact. Reverting the status setting alone cannot restore database-authored content. Preserve subsequent edits and reconcile them explicitly before changing writers again.

### Rehearse on a snapshot

Run from `backend` with a project database snapshot and a game repository containing both the import and comparison commits.

```sh
python rehearse_orders.py /path/to/copy.db game-slug /path/to/game main > rehearsal.json
```

The command opens the source read-only. It uses SQLite backup to create a private in-memory database, reads committed Git blobs, and rolls back its trial writes. Use `--as-of <Unix-seconds>` for the snapshot time when replaying expiring checkouts. The output can contain project details. Keep it private.

- `matched` requires an exact project WO, path and heading match. Leading heading punctuation is ignored for comparison only. The stored title stays intact. Both original and changed files are archived. Briefs omit the heading and metadata table. A changed body, changed non-operational metadata, or a missing original prevents automatic inclusion.
- `dependencies` contains proposals from explicit WO references in the Blocked by field. Other blockers and review links that differ from the review's recorded WO remain visible for reconciliation. No historical review gets a fabricated brief revision.
- `bulk_changes` measures a deliberately unrestricted conversion. A previous submission cannot supply a new brief pin. `guarded_changes` checks a second pass that defers existing checkouts and queued work. `first_batch` narrows the trial to ready orders without a recorded merge, review, checkout, pending answer or blocker. Inspect these candidates for implementation scope before any cutover.
- The command checks replay, stale Git publication for the first batch, database integrity and rollback. A nonzero exit flags reconciliation failures or changes in the guarded or pilot snapshots. Empty briefs and ambiguous relationships still require human review. The temporary provenance table and synthetic importer exist only in the rehearsal. This command has no live write mode.

### Limited activation after rehearsal

The separate `backend/order_pilot.py` operator command takes a game slug, full Git commit and explicit list of reviewed WO numbers. Run `--prepare /path/to/repository` against the rehearsal database. Keep its JSON output private. It includes full source text. Take a verified database backup before activation. Use the same arguments with the JSON on standard input for `--preview` and then `--apply`. Preview rolls back. Activation commits the group atomically or aborts on drift, checkout, missing brief, changed review state or projection differences. An identical retry returns the previous event.

The first brief and the original file each have a source path, commit and checksum in `work_order_sources`. Imported documents use the reserved author ID 0 for system imports. A later edit records the actual editor. Existing Git files remain archival. Full publications skip their exact WO and path pair. New conflicting paths are rejected. Use the matching kit for approved integration. Reverting the application alone cannot restore an older workflow after new edits.

## Checkout assignments

`get_assignment` builds `reviewstudio.assignment` version 1 in one read-only
transaction scoped to the game's current checkout holder and key. The same
reader supports work orders, linked reviews, tickets and handoffs. It
selects the current native revision or a Git reference for imported orders.
Confirmed targets contribute their own criteria and document links. The
game brief and guides declared in `kit/assignment.json` supplement those
links without creating roadmap relationships. Document editions are current
even when pending approval. A first worker progress event stores each
document ID with its revision and decision version. Later assignment reads
report changes against that baseline, including additions and removals.

Board publication cannot approve a review. Open confirmed prerequisites
prevent checkout and starting work. Checkpointing remains available.
See [the shared producer procedure](../kit/TEAM.md#one-assignment-per-checkout).
