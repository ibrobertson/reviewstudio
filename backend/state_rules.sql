-- Installed in the same transaction as the source tables and their first inventory.
CREATE TABLE IF NOT EXISTS state_history (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    project_slug TEXT NOT NULL REFERENCES projects(slug) ON DELETE CASCADE,
    stream TEXT NOT NULL,
    entity TEXT NOT NULL,
    wo TEXT,
    version INTEGER,
    previous TEXT,
    value TEXT,
    action TEXT NOT NULL CHECK(action IN ('baseline','insert','update','delete')),
    recorded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
);
CREATE INDEX IF NOT EXISTS state_by_entity ON state_history(project_slug,stream,entity,seq);
CREATE INDEX IF NOT EXISTS state_by_project ON state_history(project_slug,seq);
CREATE TABLE IF NOT EXISTS state_origin (
    seq INTEGER PRIMARY KEY REFERENCES state_history(seq) ON DELETE CASCADE,
    trace_id TEXT NOT NULL, user_id INTEGER, key_id INTEGER
);
CREATE TRIGGER IF NOT EXISTS state_history_update BEFORE UPDATE ON state_history
BEGIN SELECT RAISE(ABORT,'STATE_HISTORY_IMMUTABLE'); END;
CREATE TRIGGER IF NOT EXISTS state_history_delete BEFORE DELETE ON state_history
WHEN EXISTS (SELECT 1 FROM projects WHERE slug=OLD.project_slug)
BEGIN SELECT RAISE(ABORT,'STATE_HISTORY_IMMUTABLE'); END;
CREATE TRIGGER IF NOT EXISTS state_origin_update BEFORE UPDATE ON state_origin
BEGIN SELECT RAISE(ABORT,'STATE_HISTORY_IMMUTABLE'); END;
CREATE TRIGGER IF NOT EXISTS state_origin_delete BEFORE DELETE ON state_origin
WHEN EXISTS (SELECT 1 FROM state_history WHERE seq=OLD.seq)
BEGIN SELECT RAISE(ABORT,'STATE_HISTORY_IMMUTABLE'); END;

-- A question marked for discussion overrides the overall button on official feedback.
CREATE VIEW IF NOT EXISTS state_pow_wow_issues AS
SELECT f.id,f.review_id FROM feedback_entries f
WHERE f.advisory=0 AND f.decision<>'pow_wow' AND EXISTS (
    SELECT 1 FROM json_each(CASE WHEN json_valid(f.answers_json) THEN f.answers_json ELSE '[]' END) a
    WHERE CASE WHEN a.type='object' THEN json_extract(a.value,'$.pow_wow') END=1);
CREATE TRIGGER IF NOT EXISTS state_pow_wow_insert AFTER INSERT ON feedback_entries
WHEN EXISTS (SELECT 1 FROM state_pow_wow_issues WHERE id=NEW.id)
BEGIN SELECT RAISE(ABORT,'STATE_POW_WOW_REQUIRED'); END;
CREATE TRIGGER IF NOT EXISTS state_pow_wow_update AFTER UPDATE OF answers_json,decision,advisory ON feedback_entries
WHEN EXISTS (SELECT 1 FROM state_pow_wow_issues WHERE id=NEW.id)
BEGIN SELECT RAISE(ABORT,'STATE_POW_WOW_REQUIRED'); END;

-- Checking out a review gives it a target. Only submission creates a submitted_review.
-- Never infer the submission from the review target or a matching branch.
CREATE VIEW IF NOT EXISTS state_checkout_issues AS
SELECT c.project_slug,c.id,c.work_order,
    CASE WHEN c.submitted_review='' THEN 'CHECKOUT_NO_REVIEW'
         WHEN r.id IS NULL THEN 'CHECKOUT_REVIEW_MISSING'
         ELSE 'CHECKOUT_ORDER_MISMATCH' END AS code
FROM claims c LEFT JOIN reviews r ON r.id=c.submitted_review AND r.project_slug=c.project_slug
WHERE c.state='in_review' AND (r.id IS NULL OR
    (c.work_order<>'' AND r.work_order<>'' AND upper(trim(r.work_order))<>upper(trim(c.work_order))
     AND NOT ((upper(trim(r.work_order)) GLOB 'WO[-_ ]*[0-9]'
                OR upper(trim(r.work_order)) GLOB 'WO[0-9]*')
       AND ltrim(substr(trim(r.work_order),3),'-_ ') NOT GLOB '*[^0-9]*'
       AND printf('WO-%03d',CAST(ltrim(substr(trim(r.work_order),3),'-_ ') AS INTEGER))=c.work_order)));
CREATE TRIGGER IF NOT EXISTS state_claim_insert AFTER INSERT ON claims
BEGIN
    SELECT RAISE(ABORT,'STATE_SUBMISSION_REQUIRED') WHERE EXISTS
        (SELECT 1 FROM state_checkout_issues WHERE id=NEW.id);
    SELECT RAISE(ABORT,'STATE_MERGE_UNVERIFIED') WHERE NEW.verified_main<>'' OR NEW.merged_commit<>'';
END;
CREATE TRIGGER IF NOT EXISTS state_claim_update AFTER UPDATE OF state,submitted_review,work_order,
    project_slug,merged_commit,verified_main ON claims
BEGIN
    SELECT RAISE(ABORT,'STATE_CHECKOUT_CLOSED') WHERE OLD.state IN ('released','completed','expired')
        AND (OLD.state<>NEW.state OR NEW.submitted_review<>OLD.submitted_review
        OR NEW.merged_commit<>OLD.merged_commit OR NEW.verified_main<>OLD.verified_main);
    SELECT RAISE(ABORT,'STATE_SUBMISSION_REQUIRED') WHERE EXISTS
        (SELECT 1 FROM state_checkout_issues WHERE id=NEW.id);
    SELECT RAISE(ABORT,'STATE_MERGE_UNVERIFIED')
    WHERE (NEW.merged_commit<>OLD.merged_commit OR NEW.verified_main<>OLD.verified_main)
      AND NOT (OLD.state='in_review' AND NEW.state='completed' AND NEW.verified_main<>''
       AND NEW.merged_commit<>'' AND NEW.submitted_review=OLD.submitted_review AND EXISTS (
        SELECT 1 FROM merge_locks l JOIN reviews r ON r.id=l.review_id AND r.project_slug=l.project_slug
        WHERE l.project_slug=NEW.project_slug AND l.claim_id=NEW.id AND l.review_id=NEW.submitted_review
          AND l.commit_sha=NEW.merged_commit AND r.commit_sha=l.commit_sha AND r.status='approved'
          AND r.answered_by_user_id IS NOT NULL AND r.answered_by_key_id IS NULL));
END;
CREATE TRIGGER IF NOT EXISTS state_review_delete BEFORE DELETE ON reviews
WHEN EXISTS(SELECT 1 FROM projects WHERE slug=OLD.project_slug)
AND EXISTS(SELECT 1 FROM claims WHERE project_slug=OLD.project_slug
    AND ((state IN ('active','in_review') AND (submitted_review=OLD.id OR
         (target_type='review' AND target_id=OLD.id))) OR (verified_main<>'' AND submitted_review=OLD.id)))
BEGIN SELECT RAISE(ABORT,'STATE_REVIEW_REFERENCED'); END;
CREATE TRIGGER IF NOT EXISTS state_review_move BEFORE UPDATE OF work_order,project_slug,id ON reviews
WHEN (NEW.work_order<>OLD.work_order OR NEW.project_slug<>OLD.project_slug OR NEW.id<>OLD.id)
AND EXISTS(SELECT 1 FROM claims WHERE project_slug=OLD.project_slug
    AND (state IN ('active','in_review') OR verified_main<>'') AND
        (submitted_review=OLD.id OR (target_type='review' AND target_id=OLD.id)))
BEGIN SELECT RAISE(ABORT,'STATE_REVIEW_REFERENCED'); END;

-- A content-only Git refresh may leave the operations version untouched.
CREATE TRIGGER IF NOT EXISTS state_order_insert BEFORE INSERT ON production_orders
WHEN NEW.version<1 OR NEW.ops_version NOT BETWEEN 0 AND NEW.version
 OR NEW.import_version NOT BETWEEN 0 AND NEW.version
BEGIN SELECT RAISE(ABORT,'STATE_ORDER_VERSION'); END;
CREATE TRIGGER IF NOT EXISTS state_order_version BEFORE UPDATE ON production_orders
WHEN NEW.version NOT IN (OLD.version,OLD.version+1) OR NEW.ops_version>NEW.version
 OR NEW.import_version>NEW.version OR NEW.ops_version<OLD.ops_version OR NEW.import_version<OLD.import_version
 OR (NEW.stage<>OLD.stage AND (NEW.version<>OLD.version+1 OR max(NEW.ops_version,NEW.import_version)<>NEW.version))
BEGIN SELECT RAISE(ABORT,'STATE_ORDER_VERSION'); END;
DROP TRIGGER IF EXISTS state_order_stage;
CREATE TRIGGER state_order_stage BEFORE UPDATE OF stage ON production_orders
WHEN NEW.stage<>OLD.stage AND NEW.ops_version>NEW.import_version
BEGIN
    SELECT RAISE(ABORT,'STATE_ORDER_CLOSED')
        WHERE OLD.stage='done' AND OLD.ops_version>OLD.import_version;
    SELECT RAISE(ABORT,'STATE_ORDER_RESERVED')
        WHERE NEW.stage='done' AND EXISTS (
          SELECT 1 FROM claims c WHERE c.project_slug=NEW.project_slug AND c.work_order=NEW.wo
          AND (c.state='in_review' OR (c.state='active' AND (c.pool_managed=1 OR c.id IN (SELECT claim_id FROM checkout_expiry_holds) OR c.expires_at>strftime('%Y-%m-%dT%H:%M:%SZ','now')))));
    SELECT RAISE(ABORT,'STATE_MERGE_UNVERIFIED')
        WHERE NEW.stage='done' AND OLD.ops_version>OLD.import_version AND
          (EXISTS (SELECT 1 FROM native_work_orders WHERE project_slug=NEW.project_slug AND wo=NEW.wo)
           OR EXISTS (SELECT 1 FROM production_settings WHERE project_slug=NEW.project_slug AND status_owner='reviewstudio')
           OR EXISTS (SELECT 1 FROM reviews WHERE project_slug=NEW.project_slug AND work_order=NEW.wo AND commit_sha<>''))
          AND NOT EXISTS (SELECT 1 FROM claims WHERE project_slug=NEW.project_slug AND work_order=NEW.wo
            AND state='completed' AND submitted_review=NEW.review_id AND verified_main=NEW.revision AND verified_main<>'');
END;

CREATE VIEW IF NOT EXISTS state_integration_issues AS
SELECT p.project_slug,p.wo FROM production_orders p
WHERE p.stage='ready_to_integrate' AND p.ops_version>p.import_version AND (
    CASE WHEN json_valid(p.evidence_json)
         THEN json_type(p.evidence_json)<>'array' OR json_array_length(p.evidence_json)=0 ELSE 1 END
    OR NOT EXISTS (SELECT 1 FROM reviews r WHERE r.project_slug=p.project_slug
          AND r.id=p.review_id AND r.status='approved'));
CREATE TRIGGER IF NOT EXISTS state_integration_insert AFTER INSERT ON production_orders
WHEN NEW.stage='ready_to_integrate' AND EXISTS (
    SELECT 1 FROM state_integration_issues WHERE project_slug=NEW.project_slug AND wo=NEW.wo)
BEGIN SELECT RAISE(ABORT,'STATE_APPROVAL_REQUIRED'); END;
CREATE TRIGGER IF NOT EXISTS state_integration_update AFTER UPDATE OF stage,review_id,evidence_json ON production_orders
WHEN NEW.stage='ready_to_integrate' AND EXISTS (
    SELECT 1 FROM state_integration_issues WHERE project_slug=NEW.project_slug AND wo=NEW.wo)
BEGIN SELECT RAISE(ABORT,'STATE_APPROVAL_REQUIRED'); END;

-- Roadmap editions are append-only. Confirmation and acceptance are separate facts.
CREATE TRIGGER IF NOT EXISTS state_target_revision BEFORE INSERT ON roadmap_revisions
BEGIN
    SELECT RAISE(ABORT,'STATE_TARGET_VERSION') WHERE NEW.revision<>1+coalesce((
        SELECT max(revision) FROM roadmap_revisions WHERE project_slug=NEW.project_slug
         AND item_id=NEW.item_id AND milestone_id=NEW.milestone_id),0);
    SELECT RAISE(ABORT,'STATE_TARGET_CRITERIA') WHERE NEW.state='confirmed' AND
       (trim(NEW.outcome_md)='' OR json_array_length(NEW.criteria_json)=0 OR EXISTS
        (SELECT 1 FROM json_each(NEW.criteria_json) WHERE type<>'text' OR trim(value)=''));
    SELECT RAISE(ABORT,'STATE_PARENT_UNCONFIRMED') WHERE NEW.state='confirmed'
        AND NEW.item_id<>NEW.milestone_id AND NOT EXISTS (
        SELECT 1 FROM roadmap_current WHERE project_slug=NEW.project_slug
         AND item_id=NEW.milestone_id AND kind='milestone' AND state='confirmed');
    SELECT RAISE(ABORT,'STATE_MILESTONE_IN_USE') WHERE NEW.item_id=NEW.milestone_id AND NEW.state<>'confirmed'
        AND (EXISTS(SELECT 1 FROM roadmap_current WHERE project_slug=NEW.project_slug
              AND milestone_id=NEW.item_id AND kind='feature' AND state='confirmed')
          OR EXISTS(SELECT 1 FROM roadmap_current_priority WHERE project_slug=NEW.project_slug
              AND current_milestone=NEW.item_id));
END;
CREATE TRIGGER IF NOT EXISTS state_priority BEFORE INSERT ON roadmap_priorities
BEGIN
    SELECT RAISE(ABORT,'STATE_PRIORITY_VERSION') WHERE NEW.revision<>1+coalesce((
        SELECT max(revision) FROM roadmap_priorities WHERE project_slug=NEW.project_slug),0);
    SELECT RAISE(ABORT,'STATE_PARENT_UNCONFIRMED') WHERE NEW.current_milestone IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM roadmap_current WHERE project_slug=NEW.project_slug
        AND item_id=NEW.current_milestone AND kind='milestone' AND state='confirmed');
END;
CREATE TRIGGER IF NOT EXISTS state_reopen BEFORE INSERT ON studio_decisions
WHEN NEW.decision='reopened' AND NOT EXISTS (
    SELECT 1 FROM studio_decisions WHERE project_slug=NEW.project_slug AND item_id IS NEW.item_id
    AND milestone_id IS NEW.milestone_id AND document_id IS NEW.document_id AND revision=NEW.revision
    AND version=NEW.version-1 AND decision='accepted')
BEGIN SELECT RAISE(ABORT,'STATE_NOT_ACCEPTED'); END;
CREATE TRIGGER IF NOT EXISTS state_worker_version BEFORE UPDATE ON production_worker_runs
WHEN OLD.state IN ('done','abandoned') OR NEW.version<>OLD.version+1
BEGIN SELECT RAISE(ABORT,'STATE_WORKER_VERSION'); END;
CREATE TRIGGER IF NOT EXISTS state_request_closed BEFORE UPDATE OF state ON production_session_requests
WHEN OLD.state<>NEW.state AND OLD.state<>'pending'
BEGIN SELECT RAISE(ABORT,'STATE_REQUEST_CLOSED'); END;
CREATE TRIGGER IF NOT EXISTS state_grant_closed BEFORE UPDATE OF state ON production_grants
WHEN OLD.state<>NEW.state AND NOT ((OLD.state='approved' AND NEW.state IN ('consumed','expired','revoked'))
    OR (OLD.state='consumed' AND NEW.state='revoked'))
BEGIN SELECT RAISE(ABORT,'STATE_GRANT_CLOSED'); END;
CREATE TRIGGER IF NOT EXISTS state_lease_closed BEFORE UPDATE OF state ON production_leases
WHEN OLD.state<>NEW.state AND OLD.state<>'active'
BEGIN SELECT RAISE(ABORT,'STATE_LEASE_CLOSED'); END;
CREATE TRIGGER IF NOT EXISTS state_link_target BEFORE INSERT ON roadmap_feature_orders
WHEN NEW.state='confirmed' AND NOT EXISTS (
    SELECT 1 FROM roadmap_current f JOIN roadmap_current m
      ON m.project_slug=f.project_slug AND m.item_id=f.milestone_id AND m.kind='milestone'
    WHERE f.project_slug=NEW.project_slug AND f.item_id=NEW.feature_id AND f.milestone_id=NEW.milestone_id
      AND f.kind='feature' AND f.state='confirmed' AND m.state='confirmed')
BEGIN SELECT RAISE(ABORT,'STATE_TARGET_UNCONFIRMED'); END;
CREATE TRIGGER IF NOT EXISTS state_link_update BEFORE UPDATE ON roadmap_feature_orders
BEGIN
    SELECT RAISE(ABORT,'STATE_LINK_VERSION') WHERE NEW.version<>OLD.version+1;
    SELECT RAISE(ABORT,'STATE_TARGET_UNCONFIRMED') WHERE NEW.state='confirmed' AND NOT EXISTS (
        SELECT 1 FROM roadmap_current f JOIN roadmap_current m
          ON m.project_slug=f.project_slug AND m.item_id=f.milestone_id AND m.kind='milestone'
        WHERE f.project_slug=NEW.project_slug AND f.item_id=NEW.feature_id AND f.milestone_id=NEW.milestone_id
          AND f.kind='feature' AND f.state='confirmed' AND m.state='confirmed');
END;
CREATE TRIGGER IF NOT EXISTS state_edge_update BEFORE UPDATE ON roadmap_dependencies
WHEN NEW.version<>OLD.version+1
BEGIN SELECT RAISE(ABORT,'STATE_LINK_VERSION'); END;
CREATE TRIGGER IF NOT EXISTS state_link_insert AFTER INSERT ON roadmap_feature_orders
WHEN NEW.version<>1
BEGIN SELECT RAISE(ABORT,'STATE_LINK_VERSION'); END;
CREATE TRIGGER IF NOT EXISTS state_edge_insert AFTER INSERT ON roadmap_dependencies
WHEN NEW.version<>1
BEGIN SELECT RAISE(ABORT,'STATE_LINK_VERSION'); END;
