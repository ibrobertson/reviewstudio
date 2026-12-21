-- Additive. No reads from Markdown, board snapshots or imported work order text.
-- Items have stable project-local identities. Every edit adds a complete revision.
CREATE TABLE roadmap_items (
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    item_id TEXT NOT NULL,
    title TEXT NOT NULL CHECK (length(trim(title))>0),
    kind TEXT NOT NULL CHECK (kind IN ('milestone','feature')),
    number INTEGER NOT NULL CHECK (typeof(number)='integer'),
    CHECK ((kind='feature' AND number>0 AND item_id=printf('F-%03d',number)) OR
           (kind='milestone' AND number>=0 AND item_id=printf('M%d',number))),
    PRIMARY KEY (project_slug,item_id),
    UNIQUE (project_slug,kind,number)
);

-- Each milestone has its own exit check. A feature has one target per milestone it supports.
-- A milestone targets itself. This gives every decision a non-null, unambiguous scope.
CREATE TABLE roadmap_targets (
    project_slug TEXT NOT NULL,
    item_id TEXT NOT NULL,
    milestone_id TEXT NOT NULL CHECK (milestone_id LIKE 'M%'),
    PRIMARY KEY (project_slug,item_id,milestone_id),
    FOREIGN KEY (project_slug,item_id) REFERENCES roadmap_items ON DELETE CASCADE,
    FOREIGN KEY (project_slug,milestone_id) REFERENCES roadmap_items ON DELETE CASCADE,
    CHECK (item_id LIKE 'F-%' OR item_id=milestone_id)
);

CREATE TABLE roadmap_revisions (
    project_slug TEXT NOT NULL,
    item_id TEXT NOT NULL,
    milestone_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision>0),
    outcome_md TEXT NOT NULL,
    criteria_json TEXT NOT NULL CHECK (json_valid(criteria_json) AND json_type(criteria_json)='array'),
    state TEXT NOT NULL CHECK (state IN ('proposed','confirmed','retired')),
    position INTEGER NOT NULL DEFAULT 0,
    author_user_id INTEGER NOT NULL,
    author_key_id INTEGER,
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_slug,item_id,milestone_id,revision),
    FOREIGN KEY (project_slug,item_id,milestone_id) REFERENCES roadmap_targets ON DELETE CASCADE
);
CREATE INDEX roadmap_by_milestone ON roadmap_targets(project_slug,milestone_id,item_id);

CREATE TABLE roadmap_priorities (
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    revision INTEGER NOT NULL CHECK (revision>0),
    current_milestone TEXT CHECK (current_milestone LIKE 'M%'),
    priority_md TEXT NOT NULL,
    author_user_id INTEGER NOT NULL,
    author_key_id INTEGER,
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_slug,revision),
    FOREIGN KEY (project_slug,current_milestone) REFERENCES roadmap_items ON DELETE CASCADE
);

-- The event stream retains changes to the current links. A prerequisite never creates a claim.
CREATE TABLE roadmap_feature_orders (
    project_slug TEXT NOT NULL,
    feature_id TEXT NOT NULL CHECK (feature_id LIKE 'F-%'),
    milestone_id TEXT NOT NULL,
    wo TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('proposed','confirmed','removed')),
    version INTEGER NOT NULL CHECK (version>0),
    PRIMARY KEY (project_slug,feature_id,milestone_id,wo),
    FOREIGN KEY (project_slug,feature_id,milestone_id) REFERENCES roadmap_targets ON DELETE CASCADE,
    FOREIGN KEY (project_slug,wo) REFERENCES production_orders ON DELETE CASCADE
);
CREATE INDEX roadmap_by_order ON roadmap_feature_orders(project_slug,wo,state);

CREATE TABLE roadmap_dependencies (
    project_slug TEXT NOT NULL,
    waiting_wo TEXT NOT NULL,
    prerequisite_wo TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('proposed','confirmed','resolved','removed')),
    reason_md TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version>0),
    PRIMARY KEY (project_slug,waiting_wo,prerequisite_wo),
    FOREIGN KEY (project_slug,waiting_wo) REFERENCES production_orders ON DELETE CASCADE,
    FOREIGN KEY (project_slug,prerequisite_wo) REFERENCES production_orders ON DELETE CASCADE,
    CHECK (waiting_wo<>prerequisite_wo)
);
CREATE INDEX roadmap_by_prerequisite ON roadmap_dependencies(project_slug,prerequisite_wo,state);

-- After INSERT covers new edges and AFTER UPDATE covers confirming/reopening an edge.
CREATE TRIGGER roadmap_edge_insert AFTER INSERT ON roadmap_dependencies WHEN NEW.state='confirmed'
BEGIN
    SELECT RAISE(ABORT,'Dependency cycle') WHERE EXISTS (
        WITH RECURSIVE chain(wo) AS (
            SELECT NEW.prerequisite_wo
            UNION
            SELECT d.prerequisite_wo FROM roadmap_dependencies d JOIN chain c ON c.wo=d.waiting_wo
            WHERE d.project_slug=NEW.project_slug AND d.state='confirmed'
        ) SELECT 1 FROM chain WHERE wo=NEW.waiting_wo
    );
END;
CREATE TRIGGER roadmap_edge_update AFTER UPDATE ON roadmap_dependencies WHEN NEW.state='confirmed'
BEGIN
    SELECT RAISE(ABORT,'Dependency cycle') WHERE EXISTS (
        WITH RECURSIVE chain(wo) AS (
            SELECT NEW.prerequisite_wo
            UNION
            SELECT d.prerequisite_wo FROM roadmap_dependencies d JOIN chain c ON c.wo=d.waiting_wo
            WHERE d.project_slug=NEW.project_slug AND d.state='confirmed'
        ) SELECT 1 FROM chain WHERE wo=NEW.waiting_wo
    );
END;

CREATE TABLE studio_documents (
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    document_id TEXT NOT NULL CHECK (length(trim(document_id))>0),
    kind TEXT NOT NULL CHECK (length(trim(kind))>0),
    PRIMARY KEY (project_slug,document_id)
);
CREATE TABLE studio_document_revisions (
    project_slug TEXT NOT NULL,
    document_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision>0),
    title TEXT NOT NULL CHECK (length(trim(title))>0),
    body_md TEXT NOT NULL,
    author_user_id INTEGER NOT NULL,
    author_key_id INTEGER,
    created_at TEXT NOT NULL,
    PRIMARY KEY (project_slug,document_id,revision),
    FOREIGN KEY (project_slug,document_id) REFERENCES studio_documents ON DELETE CASCADE
);
-- Explicit revision links preserve what each edition of the document applied to.
CREATE TABLE studio_document_links (
    project_slug TEXT NOT NULL,
    document_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    item_id TEXT,
    wo TEXT,
    CHECK ((item_id IS NULL)<>(wo IS NULL)),
    UNIQUE (project_slug,document_id,revision,item_id),
    UNIQUE (project_slug,document_id,revision,wo),
    FOREIGN KEY (project_slug,document_id,revision) REFERENCES studio_document_revisions ON DELETE CASCADE,
    FOREIGN KEY (project_slug,item_id) REFERENCES roadmap_items ON DELETE CASCADE,
    FOREIGN KEY (project_slug,wo) REFERENCES production_orders ON DELETE CASCADE
);
CREATE INDEX studio_documents_by_item ON studio_document_links(project_slug,item_id);
CREATE INDEX studio_documents_by_order ON studio_document_links(project_slug,wo);

-- Each decision pins one edition. A later edit cannot inherit its approval.
CREATE TABLE studio_decisions (
    decision_id INTEGER PRIMARY KEY,
    project_slug TEXT NOT NULL,
    item_id TEXT,
    milestone_id TEXT,
    document_id TEXT,
    revision INTEGER NOT NULL,
    version INTEGER NOT NULL CHECK (version>0),
    decision TEXT NOT NULL CHECK (decision IN ('accepted','changes_requested','reopened')),
    evidence_md TEXT NOT NULL CHECK (length(trim(evidence_md))>0),
    check_evidence_json TEXT NOT NULL CHECK (json_valid(check_evidence_json) AND json_type(check_evidence_json)='object'),
    actor_user_id INTEGER NOT NULL,
    decided_at TEXT NOT NULL,
    CHECK ((item_id IS NULL)<>(document_id IS NULL)),
    CHECK ((item_id IS NULL)=(milestone_id IS NULL)),
    UNIQUE(project_slug,item_id,milestone_id,revision,version),
    UNIQUE(project_slug,document_id,revision,version),
    FOREIGN KEY (project_slug,item_id,milestone_id,revision) REFERENCES roadmap_revisions ON DELETE CASCADE,
    FOREIGN KEY (project_slug,document_id,revision) REFERENCES studio_document_revisions ON DELETE CASCADE
);

CREATE VIEW roadmap_current AS
SELECT r.*,i.kind,i.title,d.decision,d.decided_at,d.actor_user_id AS decided_by,coalesce(d.version,0) AS decision_version
FROM roadmap_items i JOIN roadmap_revisions r USING(project_slug,item_id)
LEFT JOIN studio_decisions d ON d.decision_id=(
    SELECT decision_id FROM studio_decisions
    WHERE project_slug=r.project_slug AND item_id=r.item_id AND milestone_id=r.milestone_id AND revision=r.revision
    ORDER BY version DESC LIMIT 1)
WHERE r.revision=(SELECT max(revision) FROM roadmap_revisions
                  WHERE project_slug=i.project_slug AND item_id=i.item_id AND milestone_id=r.milestone_id);

CREATE VIEW studio_current_documents AS
SELECT r.*,i.kind,coalesce(d.decision,'pending_approval') AS approval_status,
       d.decided_at,d.actor_user_id AS decided_by,coalesce(d.version,0) AS decision_version
FROM studio_documents i JOIN studio_document_revisions r USING(project_slug,document_id)
LEFT JOIN studio_decisions d ON d.decision_id=(
    SELECT decision_id FROM studio_decisions
    WHERE project_slug=r.project_slug AND document_id=r.document_id AND revision=r.revision
    ORDER BY version DESC LIMIT 1)
WHERE r.revision=(SELECT max(revision) FROM studio_document_revisions
                  WHERE project_slug=i.project_slug AND document_id=i.document_id);

CREATE TRIGGER studio_check_decision BEFORE INSERT ON studio_decisions
BEGIN
    SELECT RAISE(ABORT,'Only the game owner may decide') WHERE NOT EXISTS (
        SELECT 1 FROM projects WHERE slug=NEW.project_slug AND owner_user_id=NEW.actor_user_id
    );
    SELECT RAISE(ABORT,'Decision requires the current confirmed revision and version')
    WHERE NOT EXISTS (
        SELECT 1 FROM roadmap_current WHERE project_slug=NEW.project_slug AND item_id=NEW.item_id
          AND milestone_id=NEW.milestone_id AND state='confirmed' AND revision=NEW.revision AND decision_version=NEW.version-1
        UNION ALL
        SELECT 1 FROM studio_current_documents WHERE project_slug=NEW.project_slug AND document_id=NEW.document_id
          AND revision=NEW.revision AND decision_version=NEW.version-1
    );
END;

CREATE VIEW roadmap_progress AS
SELECT m.project_slug,m.item_id AS milestone_id,m.decision AS milestone_decision,
       count(f.item_id) AS feature_count,
       count(CASE WHEN f.decision='accepted' THEN 1 END) AS accepted_features
FROM roadmap_current m LEFT JOIN roadmap_current f
 ON f.project_slug=m.project_slug AND f.milestone_id=m.item_id AND f.kind='feature' AND f.state='confirmed'
WHERE m.kind='milestone' AND m.state='confirmed'
GROUP BY m.project_slug,m.item_id,m.decision;

CREATE VIEW roadmap_confirmed_orders AS
SELECT l.project_slug,f.milestone_id,l.feature_id,l.wo
FROM roadmap_feature_orders l JOIN roadmap_current f
 ON l.project_slug=f.project_slug AND l.feature_id=f.item_id AND l.milestone_id=f.milestone_id
WHERE l.state='confirmed' AND f.state='confirmed';

-- Criteria are ordered inside immutable revisions. Evidence uses the same one-based numbering.
CREATE VIEW roadmap_checks AS
SELECT r.project_slug,r.item_id,r.milestone_id,r.revision,c.key+1 AS check_number,
       c.value AS criterion_md,d.decision_id,e.value AS evidence_md
FROM roadmap_current r JOIN json_each(r.criteria_json) c
LEFT JOIN studio_decisions d ON d.project_slug=r.project_slug AND d.item_id=r.item_id
 AND d.milestone_id=r.milestone_id AND d.revision=r.revision AND d.version=r.decision_version
LEFT JOIN json_each(d.check_evidence_json) e ON e.key=CAST(c.key+1 AS TEXT);

CREATE VIEW roadmap_active_blockers AS
SELECT project_slug,waiting_wo,prerequisite_wo,reason_md,version
FROM roadmap_dependencies WHERE state='confirmed';

CREATE VIEW roadmap_current_priority AS
SELECT p.* FROM roadmap_priorities p WHERE p.revision=(
    SELECT max(revision) FROM roadmap_priorities WHERE project_slug=p.project_slug);
