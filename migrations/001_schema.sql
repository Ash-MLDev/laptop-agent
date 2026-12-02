CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS laptops (
    offer_no TEXT PRIMARY KEY CHECK (offer_no ~ '^SO[0-9]+$'),
    brand TEXT NOT NULL,
    model TEXT NOT NULL,
    cpu TEXT,
    ram_gb NUMERIC,
    ram_is_min BOOLEAN NOT NULL DEFAULT false,
    storage_gb NUMERIC,
    storage_is_min BOOLEAN NOT NULL DEFAULT false,
    screen_inch NUMERIC,
    screen_is_min BOOLEAN NOT NULL DEFAULT false,
    resolution TEXT,
    gpu TEXT,
    os TEXT,
    country TEXT,
    price_uzs BIGINT NOT NULL CHECK (price_uzs > 0),
    stock_qty INTEGER NOT NULL CHECK (stock_qty >= 0),
    warranty_months INTEGER,
    delivery_days INTEGER,
    offer_valid_until DATE,
    description TEXT NOT NULL DEFAULT '',
    source_url TEXT,
    data_flags TEXT[] NOT NULL DEFAULT '{}',
    search_text TSVECTOR GENERATED ALWAYS AS (
        to_tsvector('simple', brand || ' ' || model || ' ' || coalesce(cpu, '') || ' ' || coalesce(gpu, '') || ' ' || description)
    ) STORED
);

CREATE INDEX IF NOT EXISTS laptops_search_idx ON laptops USING GIN (search_text);
CREATE INDEX IF NOT EXISTS laptops_price_idx ON laptops (price_uzs);

CREATE TABLE IF NOT EXISTS policies (
    policy_id TEXT PRIMARY KEY,
    topic TEXT NOT NULL,
    rule TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    session_id TEXT PRIMARY KEY,
    client_name TEXT,
    client_phone TEXT,
    pd_consent_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS messages (
    id BIGSERIAL PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'tool')),
    content TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS messages_session_idx ON messages (session_id, id);

CREATE TABLE IF NOT EXISTS bookings (
    booking_id TEXT PRIMARY KEY,
    offer_no TEXT NOT NULL REFERENCES laptops,
    quantity INTEGER NOT NULL CHECK (quantity BETWEEN 1 AND 3),
    client_name TEXT NOT NULL CHECK (length(client_name) >= 2),
    client_phone TEXT NOT NULL CHECK (client_phone ~ '^\+998[0-9]{9}$'),
    unit_price_uzs BIGINT NOT NULL CHECK (unit_price_uzs > 0),
    total_uzs BIGINT NOT NULL,
    status TEXT NOT NULL CHECK (status IN('confirmed', 'cancelled', 'expired', 'completed')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at TIMESTAMPTZ NOT NULL,
    cancelled_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    confirmation_message TEXT NOT NULL,
    session_id TEXT REFERENCES sessions,
    CHECK (total_uzs = unit_price_uzs * quantity)
);

CREATE INDEX IF NOT EXISTS bookings_active_idx ON bookings (offer_no) WHERE status = 'confirmed';
CREATE INDEX IF NOT EXISTS bookings_phone_idx ON bookings (client_phone);

CREATE TABLE IF NOT EXISTS booking_events (
    id BIGSERIAL PRIMARY KEY,
    booking_id TEXT NOT NULL REFERENCES bookings,
    old_status TEXT,
    new_status TEXT NOT NULL,
    actor TEXT NOT NULL CHECK (actor IN ('client', 'agent', 'system', 'staff')),
    note TEXT,
    at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS pending_actions (
    id BIGSERIAL PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions,
    kind TEXT NOT NULL CHECK (kind IN ('consent', 'create', 'change','cancel')),
    booking_id TEXT REFERENCES bookings,
    offer_no TEXT REFERENCES laptops,
    quantity INTEGER,
    unit_price_uzs BIGINT,
    total_uzs BIGINT,
    shown_text TEXT NOT NULL,
    shown_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN('pending', 'done', 'declined','superseded'))
);
