-- Historical Git versions and the origin of the first editable brief.
CREATE TABLE work_order_sources (
    project_slug TEXT NOT NULL,
    wo TEXT NOT NULL,
    document_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    source_path TEXT NOT NULL,
    source_commit TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    PRIMARY KEY(project_slug, document_id, revision),
    FOREIGN KEY(project_slug, wo) REFERENCES native_work_orders ON DELETE CASCADE,
    FOREIGN KEY(project_slug, document_id, revision) REFERENCES studio_document_revisions ON DELETE CASCADE
);
CREATE INDEX work_order_sources_by_order ON work_order_sources(project_slug,wo);
