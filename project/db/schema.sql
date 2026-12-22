BEGIN;

CREATE TABLE risk_runs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    symbol text NOT NULL,
    seed bigint NOT NULL CHECK (seed >= 0),
    paths integer NOT NULL CHECK (paths > 0),
    horizon integer NOT NULL CHECK (horizon > 0),
    sigma double precision NOT NULL CHECK (sigma > 0),
    threads integer NOT NULL CHECK (threads > 0),
    var99 numeric(18, 2) NOT NULL,
    es99 numeric(18, 2) NOT NULL,
    total_ms numeric(12, 1) NOT NULL CHECK (total_ms >= 0),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (symbol, seed, paths, horizon, sigma, threads)
);

CREATE TABLE positions (
    symbol text PRIMARY KEY,
    qty bigint NOT NULL,
    version bigint NOT NULL DEFAULT 0 CHECK (version >= 0)
);

INSERT INTO positions (symbol, qty) VALUES ('GOLF', 100);
COMMIT;
