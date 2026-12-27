CREATE TABLE saved_searches (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, query TEXT);
CREATE INDEX idx_saved_searches_user ON saved_searches(user_id);
