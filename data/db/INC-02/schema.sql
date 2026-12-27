CREATE TABLE transactions (id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL, amount_cents INTEGER,
                           status TEXT, created_at TEXT);
CREATE TABLE payment_history (id INTEGER PRIMARY KEY, transaction_id INTEGER NOT NULL, event TEXT, at TEXT);
CREATE INDEX idx_transactions_created ON transactions(created_at);
CREATE INDEX idx_payment_history_tx ON payment_history(transaction_id);
