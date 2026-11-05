-- System-of-record schema for the SUT (shop) and the ops ledger (ops).
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

CREATE SCHEMA shop;
CREATE SCHEMA ops;

CREATE TABLE shop.users (
    id            bigserial PRIMARY KEY,
    email         text NOT NULL UNIQUE,
    password_hash text NOT NULL
);

CREATE TABLE shop.products (
    id          bigserial PRIMARY KEY,
    sku         text NOT NULL UNIQUE,
    name        text NOT NULL,
    price_cents bigint NOT NULL CHECK (price_cents > 0)
);

CREATE TABLE shop.inventory (
    product_id bigint PRIMARY KEY REFERENCES shop.products(id),
    available  bigint NOT NULL CHECK (available >= 0),
    reserved   bigint NOT NULL DEFAULT 0 CHECK (reserved >= 0),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE shop.orders (
    id          bigserial PRIMARY KEY,
    user_id     bigint NOT NULL,
    product_id  bigint NOT NULL,
    qty         int NOT NULL CHECK (qty > 0),
    status      text NOT NULL CHECK (status IN ('pending', 'paid', 'failed')),
    total_cents bigint NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE shop.payments (
    id              bigserial PRIMARY KEY,
    order_id        bigint NOT NULL,
    idempotency_key text NOT NULL UNIQUE,
    amount_cents    bigint NOT NULL,
    status          text NOT NULL CHECK (status IN ('pending', 'succeeded', 'failed')),
    provider_ref    text,
    created_at      timestamptz NOT NULL DEFAULT now()
);

-- What changed, and when. Written by the deploy/flag tooling (M2); read by the agent.
CREATE TABLE ops.deploys (
    id               bigserial PRIMARY KEY,
    service          text NOT NULL,
    version          text NOT NULL,
    previous_version text,
    config           jsonb NOT NULL DEFAULT '{}',
    actor            text NOT NULL,
    message          text NOT NULL DEFAULT '',
    ts               timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX deploys_ts_idx ON ops.deploys (ts DESC);

CREATE TABLE ops.flags (
    name       text PRIMARY KEY,
    enabled    boolean NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by text NOT NULL
);
CREATE TABLE ops.flag_events (
    id      bigserial PRIMARY KEY,
    name    text NOT NULL,
    enabled boolean NOT NULL,
    actor   text NOT NULL,
    ts      timestamptz NOT NULL DEFAULT now()
);
