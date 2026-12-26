-- A producer publishes under its pairing at save time. An owner decision is
-- independent, and always takes precedence for that particular revision.
ALTER TABLE studio_document_revisions ADD COLUMN producer_label TEXT
    CHECK (producer_label IS NULL OR (author_key_id IS NOT NULL AND length(trim(producer_label))>0));

CREATE VIEW studio_document_editions AS
SELECT r.*,i.kind,
       coalesce(d.decision, CASE WHEN r.producer_label IS NULL THEN 'pending_approval'
                                ELSE 'published' END) AS approval_status,
       d.decided_at,d.actor_user_id AS decided_by,coalesce(d.version,0) AS decision_version
FROM studio_documents i JOIN studio_document_revisions r USING(project_slug,document_id)
LEFT JOIN studio_decisions d ON d.decision_id=(
    SELECT decision_id FROM studio_decisions
    WHERE project_slug=r.project_slug AND document_id=r.document_id AND revision=r.revision
    ORDER BY version DESC LIMIT 1);

DROP VIEW studio_current_documents;
CREATE VIEW studio_current_documents AS
SELECT * FROM studio_document_editions e
WHERE e.revision=(SELECT max(revision) FROM studio_document_revisions
                  WHERE project_slug=e.project_slug AND document_id=e.document_id);
