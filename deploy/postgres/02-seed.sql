-- Deterministic seed. Sizes are chosen so that dropping orders_user_id_idx
-- turns an index lookup into a seq scan over 2M rows (fault: missing_index).
-- At 500k rows the scan took 17-35 ms warm and the fault had no user-visible
-- impact (sweep1). Postgres mem_limit caps its page cache, so this costs disk,
-- not RAM. bench: deploys.SEED_ORDERS must match.
SELECT setseed(0.42);

INSERT INTO shop.users (email, password_hash)
SELECT 'user' || g || '@example.test',
       encode(sha256(convert_to('user' || g || '@example.test:password', 'UTF8')), 'hex')
FROM generate_series(1, 10000) g;

INSERT INTO shop.products (sku, name, price_cents)
SELECT 'SKU-' || lpad(g::text, 5, '0'), 'Product ' || g, 199 + (g * 37) % 9800
FROM generate_series(1, 200) g;

-- Effectively unlimited stock so baseline traffic never 409s.
INSERT INTO shop.inventory (product_id, available)
SELECT id, 1000000000 FROM shop.products;

INSERT INTO shop.orders (user_id, product_id, qty, status, total_cents, created_at)
SELECT 1 + floor(random() * 10000)::bigint,
       1 + floor(random() * 200)::bigint,
       1 + floor(random() * 3)::int,
       'paid',
       1000,
       now() - (random() * interval '90 days')
FROM generate_series(1, 2000000);

CREATE INDEX orders_user_id_idx ON shop.orders (user_id, created_at DESC);

-- Plausible history (all >= 2 days old; benchmark resets delete anything newer).
INSERT INTO ops.deploys (service, version, previous_version, config, actor, message, ts)
SELECT s, 'v0.9.0', NULL, '{}'::jsonb, 'ci-deploy-bot', 'Initial release', now() - interval '20 days'
FROM unnest(ARRAY['gateway','auth','orders','inventory','payments','notifications','worker']) s;
INSERT INTO ops.deploys (service, version, previous_version, config, actor, message, ts)
SELECT s, 'v1.0.0', 'v0.9.0', '{}'::jsonb, 'ci-deploy-bot', m, now() - d
FROM (VALUES
    ('gateway', 'Add request ID propagation (#180)', interval '6 days'),
    ('auth', 'Session TTL to 1h (#77)', interval '9 days'),
    ('orders', 'Idempotency keys for charges (#398)', interval '4 days'),
    ('inventory', 'Cache product list for 10s (#361)', interval '5 days'),
    ('payments', 'Mutual TLS to provider (#122)', interval '3 days'),
    ('notifications', 'Move email sending to provider API (#88)', interval '7 days'),
    ('worker', 'Reclaim idle pending messages (#51)', interval '2 days 4 hours')
) AS t(s, m, d);

INSERT INTO ops.flags (name, enabled, updated_by) VALUES
    ('new_pricing', false, 'bootstrap'),
    ('payments_fallback_provider', false, 'bootstrap'),
    ('inventory_request_coalescing', false, 'bootstrap');

ANALYZE;
