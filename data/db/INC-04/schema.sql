CREATE TABLE stock (sku TEXT PRIMARY KEY, warehouse_id INTEGER, quantity INTEGER);
CREATE TABLE reservations (id INTEGER PRIMARY KEY, sku TEXT NOT NULL, quantity INTEGER, created_at TEXT);
CREATE INDEX idx_reservations_sku ON reservations(sku);
