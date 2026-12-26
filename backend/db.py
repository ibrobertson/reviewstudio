"""SQLite schema and helpers for ReviewStudio."""
from __future__ import annotations

import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator


def env_str(name: str, default: str = "") -> str:
    """Read a REVIEW_STUDIO_* env var, falling back to legacy REVIEW_HUB_*."""
    if name.startswith("REVIEW_STUDIO_"):
        val = os.environ.get(name)
        if val is not None:
            return val
        legacy = os.environ.get("REVIEW_HUB_" + name[len("REVIEW_STUDIO_"):])
        if legacy is not None:
            return legacy
        return default
    val = os.environ.get(name)
    return default if val is None else val


def env_int(name: str, default: int, lo: int = 0, hi: int | None = None) -> int:
    raw = env_str(name, "").strip()
    try:
        val = int(raw) if raw else default
    except ValueError:
        val = default
    if val < lo:
        val = lo
    if hi is not None and val > hi:
        val = hi
    return val


DATA_DIR = Path(env_str("REVIEW_STUDIO_DATA", "/data"))
_NEW_DB_PATH = DATA_DIR / "reviewstudio.db"
_LEGACY_DB_PATH = DATA_DIR / "review_hub.db"
DB_PATH = _LEGACY_DB_PATH if (_LEGACY_DB_PATH.exists() and not _NEW_DB_PATH.exists()) else _NEW_DB_PATH
UPLOADS_DIR = DATA_DIR / "uploads"
REDLINES_DIR = DATA_DIR / "redlines"
TICKETS_DIR = DATA_DIR / "tickets"

DEFAULT_QUOTA_MB = env_int("REVIEW_STUDIO_DEFAULT_QUOTA_MB", 500, lo=0)
MAX_FILE_MB = env_int("REVIEW_STUDIO_MAX_FILE_MB", 100, lo=1)
MAX_FILE_BYTES = MAX_FILE_MB * 1024 * 1024
MAX_DATA_URL_BYTES = env_int("REVIEW_STUDIO_MAX_DATA_URL_MB", 15, lo=1) * 1024 * 1024

DEFAULT_DEPARTMENTS = json.loads(
    (Path(__file__).resolve().parents[1] / "kit" / "review-site" / "departments.json").read_text()
)


def producer_profile(conn, project, key_id):
    if not key_id:
        return None
    row = conn.execute("""SELECT harness,computer FROM producer_profiles
                          WHERE project_slug=? AND key_id=?""", (project, key_id)).fetchone()
    return dict(row, label=f"{row['harness']} on {row['computer']}") if row else None


SCHEMA = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS projects (
    slug TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    departments_json TEXT NOT NULL,
    board_json TEXT NOT NULL DEFAULT '{}',
    roadmap_html TEXT NOT NULL DEFAULT '',
    board_updated_at TEXT NOT NULL DEFAULT '',
    owner_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    storage_quota_mb INTEGER NOT NULL DEFAULT 500,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS reviews (
    id TEXT PRIMARY KEY,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    thread_key TEXT NOT NULL DEFAULT '',
    round_label TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    dept TEXT NOT NULL DEFAULT 'general',
    agent TEXT NOT NULL DEFAULT '',
    work_order TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'needs_review',
    questions_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_reviews_project ON reviews(project_slug, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_reviews_thread ON reviews(project_slug, thread_key);

CREATE TABLE IF NOT EXISTS review_views (
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    first_seen TEXT NOT NULL,
    PRIMARY KEY (review_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_review_views_user ON review_views(user_id);
CREATE TABLE IF NOT EXISTS review_reactions (
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    emoji TEXT NOT NULL,
    PRIMARY KEY (review_id, user_id)
);
CREATE TABLE IF NOT EXISTS feedback_reactions (
    item_id INTEGER NOT NULL REFERENCES feedback_entries(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    emoji TEXT NOT NULL,
    PRIMARY KEY(item_id, user_id)
);
CREATE TABLE IF NOT EXISTS reply_reactions (
    item_id INTEGER NOT NULL REFERENCES replies(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    emoji TEXT NOT NULL,
    PRIMARY KEY(item_id, user_id)
);
CREATE TABLE IF NOT EXISTS review_requests (
    review_id TEXT PRIMARY KEY REFERENCES reviews(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    requested_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    requested_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS idea_publications (
    ticket_id TEXT PRIMARY KEY REFERENCES tickets(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS idea_votes (
    ticket_id TEXT NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    PRIMARY KEY(ticket_id, user_id)
);
CREATE TABLE IF NOT EXISTS activity_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    project_slug TEXT NOT NULL,
    owner_id INTEGER,
    actor TEXT NOT NULL,
    category TEXT NOT NULL,
    action TEXT NOT NULL,
    subject TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS activity_by_project ON activity_log(project_slug,id);
CREATE INDEX IF NOT EXISTS activity_by_owner ON activity_log(owner_id,id);
CREATE TABLE IF NOT EXISTS release_notes (
    token TEXT PRIMARY KEY,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    owner_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    game TEXT NOT NULL,
    entries_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_release_notes_project ON release_notes(project_slug);

CREATE TABLE IF NOT EXISTS media_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    kind TEXT NOT NULL,
    caption TEXT NOT NULL DEFAULT '',
    sort_order INTEGER NOT NULL DEFAULT 0,
    width INTEGER NOT NULL DEFAULT 0,
    height INTEGER NOT NULL DEFAULT 0,
    thumb_path TEXT NOT NULL DEFAULT '',
    is_attachment INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_media_review ON media_items(review_id, sort_order);

CREATE TABLE IF NOT EXISTS feedback_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    answers_json TEXT NOT NULL DEFAULT '[]',
    general_comment TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL DEFAULT 'answered',
    collected_at TEXT,
    collected_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feedback_review ON feedback_entries(review_id, created_at DESC);

CREATE TABLE IF NOT EXISTS redlines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    media_id INTEGER REFERENCES media_items(id) ON DELETE SET NULL,
    media_filename TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'image_redline',
    timestamp_sec REAL,
    annotations_json TEXT NOT NULL DEFAULT '[]',
    overall_comment TEXT NOT NULL DEFAULT '',
    rendered_path TEXT NOT NULL DEFAULT '',
    base_frame_path TEXT NOT NULL DEFAULT '',
    collected_at TEXT,
    collected_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_redlines_review ON redlines(review_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_redlines_media ON redlines(media_id);

CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    item_key TEXT NOT NULL,
    kind TEXT NOT NULL,
    ref_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL,
    why TEXT NOT NULL DEFAULT '',
    review_id TEXT NOT NULL DEFAULT '',
    options_json TEXT NOT NULL DEFAULT '[]',
    proposal_index INTEGER NOT NULL DEFAULT -1,
    status TEXT NOT NULL DEFAULT 'pending',
    answer TEXT NOT NULL DEFAULT '',
    comment TEXT NOT NULL DEFAULT '',
    collected_at TEXT,
    collected_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(project_slug, item_key)
);
CREATE INDEX IF NOT EXISTS idx_decisions_project ON decisions(project_slug, status);
CREATE INDEX IF NOT EXISTS idx_decisions_review ON decisions(project_slug, review_id);

CREATE TABLE IF NOT EXISTS tickets (
    id TEXT PRIMARY KEY,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    title TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'task',
    area TEXT NOT NULL DEFAULT 'unsure',
    priority TEXT NOT NULL DEFAULT 'soon',
    milestone TEXT NOT NULL DEFAULT 'producer decides',
    details TEXT NOT NULL DEFAULT '',
    review_id TEXT NOT NULL DEFAULT '',
    media_filename TEXT NOT NULL DEFAULT '',
    attachment_path TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'inbox',
    filed_as TEXT NOT NULL DEFAULT '',
    collected_at TEXT,
    collected_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tickets_project ON tickets(project_slug, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tickets_review ON tickets(review_id);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'friend',
    can_create_projects INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

-- Replies under feedback, redlines and ideas (v1.10.0, see replies.py)
CREATE TABLE IF NOT EXISTS replies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    project_slug TEXT NOT NULL,
    review_id TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL,
    mentions_json TEXT NOT NULL DEFAULT '[]',
    author_name TEXT NOT NULL DEFAULT '',
    author_username TEXT NOT NULL DEFAULT '',
    author_user_id INTEGER,
    author_role TEXT NOT NULL DEFAULT 'friend',
    forwarded_at TEXT,
    collected_at TEXT,
    collected_by TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_replies_target ON replies(target_type, target_id);
CREATE INDEX IF NOT EXISTS idx_replies_project ON replies(project_slug);
CREATE INDEX IF NOT EXISTS idx_replies_review ON replies(review_id);

-- In-app notifications and each person's choice of kinds (v1.11.0, see notifications.py)
CREATE TABLE IF NOT EXISTS review_bookmarks (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    review_id TEXT NOT NULL REFERENCES reviews(id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, review_id)
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    actor_name TEXT NOT NULL DEFAULT '',
    project_slug TEXT NOT NULL DEFAULT '',
    review_id TEXT NOT NULL DEFAULT '',
    target_type TEXT NOT NULL DEFAULT '',
    target_id TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    read_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, id);
CREATE TABLE IF NOT EXISTS notification_prefs (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    prefs_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    key_prefix TEXT NOT NULL,
    key_hash TEXT NOT NULL UNIQUE,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    project_slug TEXT NOT NULL DEFAULT '',
    last_used_at TEXT NOT NULL DEFAULT '',
    revoked INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS producer_pairings (
    token_hash TEXT PRIMARY KEY,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    harness TEXT NOT NULL,
    computer TEXT NOT NULL COLLATE NOCASE,
    repair_id INTEGER REFERENCES api_keys(id) ON DELETE CASCADE,
    expires INTEGER NOT NULL,
    UNIQUE(project_slug,user_id,harness,computer)
);

CREATE TABLE IF NOT EXISTS producer_profiles (
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    key_id INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    harness TEXT NOT NULL,
    computer TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_setup_at TEXT,
    PRIMARY KEY(project_slug, key_id)
);

CREATE TABLE IF NOT EXISTS default_agents (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    key_id INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    PRIMARY KEY(user_id, project_slug)
);

CREATE TABLE IF NOT EXISTS user_grants (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    scope_type TEXT NOT NULL,
    project_slug TEXT NOT NULL DEFAULT '',
    scope_value TEXT NOT NULL,
    permission TEXT NOT NULL DEFAULT 'commenter',
    created_at TEXT NOT NULL,
    UNIQUE(user_id, scope_type, project_slug, scope_value)
);
CREATE INDEX IF NOT EXISTS idx_grants_user ON user_grants(user_id);
CREATE INDEX IF NOT EXISTS idx_grants_project ON user_grants(project_slug);

CREATE TABLE IF NOT EXISTS share_links (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token TEXT NOT NULL UNIQUE,
    label TEXT NOT NULL DEFAULT '',
    scope_type TEXT NOT NULL,
    project_slug TEXT NOT NULL DEFAULT '',
    scope_value TEXT NOT NULL,
    permission TEXT NOT NULL DEFAULT 'commenter',
    expires_at TEXT NOT NULL DEFAULT '',
    revoked INTEGER NOT NULL DEFAULT 0,
    use_count INTEGER NOT NULL DEFAULT 0,
    created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_shares_scope ON share_links(scope_type, scope_value);

CREATE TABLE IF NOT EXISTS login_failures (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scope TEXT NOT NULL,
    key TEXT NOT NULL,
    at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_login_failures ON login_failures(scope, key, at);

-- Team checkouts / renewable work leases (v1.15.0, see claims.py)
CREATE TABLE IF NOT EXISTS claims (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    target_type TEXT NOT NULL,
    target_id TEXT NOT NULL,
    work_order TEXT NOT NULL DEFAULT '',
    dept TEXT NOT NULL DEFAULT '',
    claimed_by_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    claimed_by_key_id INTEGER,
    claimed_by_name TEXT NOT NULL DEFAULT '',
    agent_name TEXT NOT NULL DEFAULT '',
    branch TEXT NOT NULL DEFAULT '',
    pr_url TEXT NOT NULL DEFAULT '',
    paths_json TEXT NOT NULL DEFAULT '[]',
    note TEXT NOT NULL DEFAULT '',
    state TEXT NOT NULL DEFAULT 'active',
    claimed_at TEXT NOT NULL,
    heartbeat_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    closed_at TEXT,
    closed_by_user_id INTEGER
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_claims_active_target
    ON claims(project_slug, target_type, target_id)
    WHERE state IN ('active', 'in_review');
CREATE UNIQUE INDEX IF NOT EXISTS idx_claims_active_wo
    ON claims(project_slug, work_order)
    WHERE work_order != '' AND state IN ('active', 'in_review');
CREATE INDEX IF NOT EXISTS idx_claims_project_state
    ON claims(project_slug, state, claimed_at DESC);

CREATE TABLE IF NOT EXISTS listeners (
    game TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    key_id INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    mode TEXT NOT NULL DEFAULT 'manual',
    client TEXT NOT NULL DEFAULT '',
    seen INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(game,key_id)
);
CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    game TEXT NOT NULL,
    key_id INTEGER NOT NULL,
    claim_id INTEGER REFERENCES claims(id) ON DELETE CASCADE,
    review_id TEXT,
    feedback_id INTEGER NOT NULL DEFAULT 0,
    state TEXT NOT NULL DEFAULT 'queued',
    token TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    updated INTEGER NOT NULL,
    FOREIGN KEY(game,key_id) REFERENCES listeners(game,key_id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS delivery_queue ON deliveries(game,key_id,state,id);
CREATE UNIQUE INDEX IF NOT EXISTS delivery_event ON deliveries(claim_id,key_id,review_id,feedback_id)
    WHERE state != 'cancelled';
CREATE TRIGGER IF NOT EXISTS invalidate_delivery AFTER UPDATE OF claimed_by_key_id,state ON claims
WHEN OLD.claimed_by_key_id IS NOT NEW.claimed_by_key_id OR NEW.state NOT IN ('active','in_review')
BEGIN
    UPDATE deliveries SET state='cancelled', token=NULL WHERE claim_id=NEW.id
        AND state IN ('queued','received','working','failed','notified');
END;
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_offset(**kwargs: Any) -> str:
    return (datetime.now(timezone.utc) + timedelta(**kwargs)).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None


def in_chunks(values: Iterable[Any], size: int = 450) -> Iterator[list[Any]]:
    buf: list[Any] = []
    for v in values:
        buf.append(v)
        if len(buf) >= size:
            yield buf
            buf = []
    if buf:
        yield buf


def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
    cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    if column not in cols:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def _producer_defaults(conn: sqlite3.Connection) -> None:
    """Distinguish a saved owner decision from the old unchecked default."""
    if any(row["name"] == "policy_explicit" for row in conn.execute("PRAGMA table_info(producer_profiles)")):
        return
    conn.execute("SAVEPOINT producer_defaults")
    conn.execute("ALTER TABLE producer_profiles ADD COLUMN policy_explicit INTEGER NOT NULL DEFAULT 0")
    # Only the owner endpoint wrote these events. A missing event and a zero
    # meant the old default. Keep explicit opt-outs even across a repair.
    conn.execute("""UPDATE producer_profiles AS p SET policy_explicit=1
        WHERE p.interactive=1 OR (
          SELECT json_extract(payload_json,'$.enabled') FROM production_events
          WHERE project_slug=p.project_slug AND kind='interactive_policy'
            AND subject=CAST(p.key_id AS TEXT)
          ORDER BY seq DESC LIMIT 1
        )=0""")
    conn.execute("RELEASE producer_defaults")


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
    REDLINES_DIR.mkdir(parents=True, exist_ok=True)
    TICKETS_DIR.mkdir(parents=True, exist_ok=True)
    with get_conn() as conn:
        conn.executescript(SCHEMA)
        _ensure_column(conn, "producer_profiles", "connection_id", "TEXT")
        _ensure_column(conn, "producer_profiles", "interactive", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "redlines", "base_frame_path", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "tickets", "attachment_path", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "media_items", "size_bytes", "INTEGER NOT NULL DEFAULT 0")
        # v1.13.0: subject galleries (several images of one subject open as one full-screen gallery)
        _ensure_column(conn, "media_items", "subject", "TEXT NOT NULL DEFAULT ''")
        # v1.14.0 / v1.15.0: team collaboration, authorship, branch/PR metadata, server WO counter
        _ensure_column(conn, "reviews", "created_by_user_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL")
        _ensure_column(conn, "reviews", "created_by_key_id", "INTEGER")
        _ensure_column(conn, "reviews", "branch", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "reviews", "pr_url", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "notifications", "community_comment_id", "INTEGER")
        _ensure_column(conn, "users", "show_review_views", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "projects", "next_wo_number", "INTEGER NOT NULL DEFAULT 1")
        _ensure_column(conn, "claims", "claimed_by_key_id", "INTEGER")
        # Multi-creator & quota columns (v1.3.0)
        _ensure_column(conn, "users", "can_create_projects", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "projects", "owner_user_id", "INTEGER REFERENCES users(id) ON DELETE SET NULL")
        _ensure_column(conn, "projects", "storage_quota_mb", f"INTEGER NOT NULL DEFAULT {DEFAULT_QUOTA_MB}")
        _ensure_column(conn, "api_keys", "project_slug", "TEXT NOT NULL DEFAULT ''")
        # v1.5.0: ask the user to pick a new password at next sign-in
        _ensure_column(conn, "users", "must_change_password", "INTEGER NOT NULL DEFAULT 0")
        # v1.8.0: signed-in devices list (which browser, from where, last active)
        _ensure_column(conn, "sessions", "public_id", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "sessions", "user_agent", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "sessions", "ip", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "sessions", "last_seen_at", "TEXT")
        for r in conn.execute("SELECT token_hash FROM sessions WHERE public_id = ''").fetchall():
            conn.execute(
                "UPDATE sessions SET public_id = ? WHERE token_hash = ?",
                (secrets.token_urlsafe(9), r["token_hash"]),
            )
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_sessions_public_id ON sessions(public_id)")
        # v1.8.0: optional expiry for agent API keys ('' = never expires)
        _ensure_column(conn, "api_keys", "expires_at", "TEXT NOT NULL DEFAULT ''")
        # Auth / author / advisory columns on feedback_entries, redlines & tickets
        for tbl in ("feedback_entries", "redlines", "tickets"):
            _ensure_column(conn, tbl, "author_name", "TEXT NOT NULL DEFAULT ''")
            _ensure_column(conn, tbl, "author_user_id", "INTEGER")
            _ensure_column(conn, tbl, "author_role", "TEXT NOT NULL DEFAULT 'owner'")
            _ensure_column(conn, tbl, "advisory", "INTEGER NOT NULL DEFAULT 0")
            _ensure_column(conn, tbl, "forwarded_at", "TEXT")
        for table in ("reviews", "decisions"):
            _ensure_column(conn, table, "answered_by_user_id", "INTEGER")
            _ensure_column(conn, table, "answered_by_key_id", "INTEGER")
            _ensure_column(conn, table, "answered_by_name", "TEXT NOT NULL DEFAULT ''")
            _ensure_column(conn, table, "answered_at", "TEXT")
        _ensure_column(conn, "feedback_entries", "author_key_id", "INTEGER")
        _ensure_column(conn, "feedback_entries", "submitted_decision", "TEXT")
        _ensure_column(conn, "tickets", "author_key_id", "INTEGER")
        conn.execute("""UPDATE tickets SET author_name=(SELECT display_name || ' (@' || username || ')' FROM users WHERE id=tickets.author_user_id)
                        WHERE author_name='' AND author_user_id IN (SELECT id FROM users)""")
        # Only the cleared-study publisher sets this. Legacy unpinned reviews retain their semantics.
        _ensure_column(conn, "reviews", "study_json", "TEXT")
        _ensure_column(conn, "reviews", "commit_sha", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "reviews", "diff_stat", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "reviews", "diff_text", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "claims", "submitted_review", "TEXT NOT NULL DEFAULT ''")
        # Manual completion also closes a checkout. Only finish_merge records the reviewed commit.
        _ensure_column(conn, "claims", "merged_commit", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "claims", "verified_main", "TEXT NOT NULL DEFAULT ''")
        conn.execute("""CREATE TABLE IF NOT EXISTS game_github (
            project_slug TEXT PRIMARY KEY REFERENCES projects(slug) ON DELETE CASCADE,
            key_id TEXT NOT NULL UNIQUE, public_key TEXT NOT NULL,
            repository TEXT NOT NULL DEFAULT '', checked_at TEXT NOT NULL DEFAULT '',
            main_head TEXT NOT NULL DEFAULT '')""")
        _ensure_column(conn, "listeners", "kit_commit", "TEXT NOT NULL DEFAULT ''")
        # One-click kit updates: what the listener supports, the owner's choices, and the last result.
        _ensure_column(conn, "listeners", "quota_until", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "listeners", "features", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "listeners", "kit_auto_update", "INTEGER NOT NULL DEFAULT 0")
        # v1.22.0: "Since your last visit" strip (see catchup.py). seen_at is the latest
        # activity on the game; since is where the current visit's catch-up starts.
        conn.execute("""CREATE TABLE IF NOT EXISTS project_visits (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
            seen_at TEXT NOT NULL,
            since TEXT NOT NULL,
            PRIMARY KEY(user_id, project_slug))""")
        # When a checkout was last handed to its current holder ('' = never handed over).
        _ensure_column(conn, "claims", "assigned_at", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "listeners", "kit_update_requested", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "listeners", "kit_update_sent", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "listeners", "kit_update_target", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "listeners", "kit_update_result", "TEXT NOT NULL DEFAULT ''")
        conn.execute("""CREATE TABLE IF NOT EXISTS kit_downloads (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            kit_commit TEXT NOT NULL DEFAULT '',
            downloaded_at INTEGER NOT NULL DEFAULT 0)""")
        _ensure_column(conn, "deliveries", "error_summary", "TEXT NOT NULL DEFAULT ''")
        _ensure_column(conn, "deliveries", "error_detail", "TEXT NOT NULL DEFAULT ''")
        conn.execute("""CREATE TABLE IF NOT EXISTS merge_locks (
            project_slug TEXT PRIMARY KEY REFERENCES projects(slug) ON DELETE CASCADE,
            claim_id INTEGER UNIQUE NOT NULL REFERENCES claims(id) ON DELETE CASCADE,
            review_id TEXT NOT NULL, commit_sha TEXT NOT NULL, started_at TEXT NOT NULL,
            user_id INTEGER NOT NULL, key_id INTEGER, attempt TEXT NOT NULL)""")
        # Production sessions (docs/production-sessions.md): orders, events, grants, leases, runs.
        import production
        production.init_schema(conn)
        _producer_defaults(conn)
        import department_exchange
        department_exchange.init_schema(conn)
        for table in ("claims", "deliveries", "merge_locks"):
            _ensure_column(conn, table, "production_lease_id", "INTEGER")
        _ensure_column(conn, "deliveries", "execution", "INTEGER NOT NULL DEFAULT 0")
        # A checkout can return to the same holder within one timestamp tick.
        for table in ("claims", "production_worker_runs"):
            _ensure_column(conn, table, "assignment_version", "INTEGER NOT NULL DEFAULT 0")
        _ensure_column(conn, "claims", "pool_managed", "INTEGER NOT NULL DEFAULT 0")
        import producer_pool
        producer_pool.install(conn)
        import roadmap
        roadmap.init_schema(conn)
        import state_tracking
        state_tracking.install(conn)
        import review_parents
        review_parents.install(conn)
        # Recover only recorded official authors. Never substitute the current game owner.
        conn.execute("""UPDATE reviews AS r SET
            (answered_by_user_id,answered_by_key_id,answered_by_name,answered_at) =
            (SELECT author_user_id,author_key_id,COALESCE(author_name,''),created_at
             FROM feedback_entries WHERE review_id=r.id AND advisory=0
             ORDER BY created_at DESC,id DESC LIMIT 1)
            WHERE answered_at IS NULL AND status IN ('answered','approved','changes_requested','pow_wow')
            AND EXISTS (SELECT 1 FROM feedback_entries WHERE review_id=r.id AND advisory=0)""")
        # Backfill legacy owner permissions and unowned projects (never reassign orphaned api_keys)
        conn.execute("UPDATE users SET can_create_projects = 1 WHERE role = 'owner'")
        primary_owner = conn.execute(
            "SELECT id FROM users WHERE role = 'owner' ORDER BY id ASC LIMIT 1"
        ).fetchone()
        if primary_owner:
            oid = primary_owner["id"]
            conn.execute(
                "UPDATE projects SET owner_user_id = ?, storage_quota_mb = 0 WHERE owner_user_id IS NULL",
                (oid,),
            )


def dir_size_bytes(path: Path) -> int:
    if not path.exists():
        return 0
    total = 0
    for p in path.rglob("*"):
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError:
            pass
    return total


def project_storage_bytes(slug: str) -> int:
    """Exact total bytes on disk for a project's uploads, thumbnails, redlines, and ticket attachments."""
    if not slug or "/" in slug or "\\" in slug or slug in (".", ".."):
        return 0
    return (
        dir_size_bytes(UPLOADS_DIR / slug)
        + dir_size_bytes(REDLINES_DIR / slug)
        + dir_size_bytes(TICKETS_DIR / slug)
    )


@contextmanager
def get_conn(immediate: bool = False) -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(DB_PATH), timeout=15, isolation_level=None if immediate else "")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    import state_tracking
    try:
        state_tracking.attach_origin(conn)
        if immediate:
            conn.execute("BEGIN IMMEDIATE")
        yield conn
        if immediate:
            if conn.in_transaction:
                conn.execute("COMMIT")
        else:
            conn.commit()
    except Exception as exc:
        if immediate:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
        else:
            conn.rollback()
        if (isinstance(exc, sqlite3.IntegrityError) and str(exc).startswith("STATE_")
                and state_tracking.request_state.get() is not None):
            raise state_tracking.StateConflict(str(exc)) from exc
        raise
    finally:
        conn.close()


def ensure_project(
    conn: sqlite3.Connection,
    slug: str,
    name: str | None = None,
    departments: list[dict] | None = None,
    owner_user_id: int | None = None,
    storage_quota_mb: int | None = None,
    allow_update: bool = False,
) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM projects WHERE slug = ?", (slug,)).fetchone()
    if row:
        if allow_update:
            if name and name != row["name"]:
                conn.execute("UPDATE projects SET name = ? WHERE slug = ?", (name, slug))
            if departments:
                conn.execute(
                    "UPDATE projects SET departments_json = ? WHERE slug = ?",
                    (json.dumps(departments), slug),
                )
            return conn.execute("SELECT * FROM projects WHERE slug = ?", (slug,)).fetchone()
        return row
    display = name or slug.replace("-", " ").title()
    depts = departments or DEFAULT_DEPARTMENTS
    quota = DEFAULT_QUOTA_MB if storage_quota_mb is None else max(0, int(storage_quota_mb))
    conn.execute(
        """INSERT INTO projects (slug, name, description, departments_json, owner_user_id, storage_quota_mb, created_at)
           VALUES (?, ?, '', ?, ?, ?, ?)""",
        (slug, display, json.dumps(depts), owner_user_id, quota, utc_now()),
    )
    return conn.execute("SELECT * FROM projects WHERE slug = ?", (slug,)).fetchone()
