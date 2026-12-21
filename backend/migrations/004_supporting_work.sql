-- Scope belongs to this edition of a feature within a particular milestone.
ALTER TABLE roadmap_revisions ADD COLUMN supporting INTEGER NOT NULL DEFAULT 0
    CHECK (supporting IN (0,1) AND (supporting=0 OR item_id LIKE 'F-%'));

DROP VIEW roadmap_progress;
CREATE VIEW roadmap_progress AS
SELECT m.project_slug,m.item_id AS milestone_id,m.decision AS milestone_decision,
       count(CASE WHEN f.supporting=0 THEN 1 END) AS feature_count,
       count(CASE WHEN f.supporting=0 AND f.decision='accepted' THEN 1 END) AS accepted_features,
       count(CASE WHEN f.supporting=1 THEN 1 END) AS supporting_features
FROM roadmap_current m LEFT JOIN roadmap_current f
 ON f.project_slug=m.project_slug AND f.milestone_id=m.item_id AND f.kind='feature' AND f.state='confirmed'
WHERE m.kind='milestone' AND m.state='confirmed'
GROUP BY m.project_slug,m.item_id,m.decision;
