CREATE TABLE carts (id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, updated_at TEXT);
CREATE TABLE checkout_orders (id INTEGER PRIMARY KEY, cart_id INTEGER NOT NULL, status TEXT, created_at TEXT);
CREATE INDEX idx_carts_customer ON carts(customer_id);
CREATE INDEX idx_checkout_orders_cart ON checkout_orders(cart_id);
