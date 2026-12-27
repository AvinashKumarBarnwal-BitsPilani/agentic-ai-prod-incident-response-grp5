CREATE TABLE orders (id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, status TEXT, total_cents INTEGER,
                     updated_at TEXT);
CREATE TABLE invoices (id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL, sent_at TEXT);
CREATE INDEX idx_orders_customer ON orders(customer_id);
CREATE INDEX idx_invoices_order ON invoices(order_id);
