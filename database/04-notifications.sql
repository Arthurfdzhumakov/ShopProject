\connect payments_db

CREATE TABLE IF NOT EXISTS processed_notifications (
    payment_id INTEGER PRIMARY KEY,
    processed_at TIMESTAMPTZ DEFAULT NOW()
);
