ALTER TABLE pending_actions
    ADD COLUMN IF NOT EXISTS client_name TEXT,
    ADD COLUMN IF NOT EXISTS client_phone TEXT,
    ADD COLUMN IF NOT EXISTS language TEXT NOT NULL DEFAULT 'en' CHECK (language IN ('en', 'ru', 'uz'));

CREATE INDEX IF NOT EXISTS pending_actions_session_idx ON pending_actions (session_id) WHERE status = 'pending';
CREATE INDEX IF NOT EXISTS bookings_session_idx ON bookings (session_id);
