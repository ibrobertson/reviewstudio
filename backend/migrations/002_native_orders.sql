-- A row opts this WO into ReviewStudio authorship, independent of the game's legacy status setting.
CREATE TABLE native_work_orders (
    project_slug TEXT NOT NULL,
    wo TEXT NOT NULL,
    document_id TEXT NOT NULL,
    PRIMARY KEY (project_slug,wo),
    UNIQUE (project_slug,document_id),
    UNIQUE (project_slug,wo,document_id),
    FOREIGN KEY (project_slug,wo) REFERENCES production_orders ON DELETE CASCADE,
    FOREIGN KEY (project_slug,document_id) REFERENCES studio_documents ON DELETE CASCADE
);

CREATE TABLE native_review_briefs (
    review_id TEXT PRIMARY KEY REFERENCES reviews(id) ON DELETE CASCADE,
    project_slug TEXT NOT NULL,
    wo TEXT NOT NULL,
    document_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    FOREIGN KEY (project_slug,wo,document_id) REFERENCES native_work_orders(project_slug,wo,document_id) ON DELETE CASCADE,
    FOREIGN KEY (project_slug,document_id,revision) REFERENCES studio_document_revisions ON DELETE CASCADE
);
CREATE INDEX native_review_by_order ON native_review_briefs(project_slug,wo,revision);

CREATE VIEW native_order_heads AS
SELECT n.project_slug,n.wo,n.document_id,max(r.revision) AS brief_revision
FROM native_work_orders n JOIN studio_document_revisions r USING(project_slug,document_id)
GROUP BY n.project_slug,n.wo,n.document_id;
