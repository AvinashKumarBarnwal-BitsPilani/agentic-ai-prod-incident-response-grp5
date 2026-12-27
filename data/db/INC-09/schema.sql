CREATE TABLE report_runs (id INTEGER PRIMARY KEY, report_id INTEGER NOT NULL, status TEXT, finished_at TEXT);
CREATE TABLE report_archive (id INTEGER PRIMARY KEY, report_id INTEGER, status TEXT, finished_at TEXT);
CREATE INDEX idx_report_runs_report ON report_runs(report_id);
