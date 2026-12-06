-- One row per clause of uzum_trade_agreements.pdf, with its embedding for similarity search
CREATE TABLE IF NOT EXISTS term_clauses (
    document TEXT NOT NULL,
    clause TEXT NOT NULL,
    text TEXT NOT NULL,
    embedding vector(1024) NOT NULL, -- 1024 = bge-m3 embedding size; another EMBED_MODEL needs its own size here
    PRIMARY KEY (document, clause)
);
