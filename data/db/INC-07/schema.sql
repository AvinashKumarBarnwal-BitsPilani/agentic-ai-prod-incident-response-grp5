CREATE TABLE outbox (id INTEGER PRIMARY KEY, channel TEXT, recipient TEXT, status TEXT, created_at TEXT);
CREATE INDEX idx_outbox_status ON outbox(status);
