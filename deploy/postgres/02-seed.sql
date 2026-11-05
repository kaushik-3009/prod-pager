-- Deterministic seed. Sizes are chosen so that dropping orders_user_id_idx
-- turns an index lookup into a seq scan over ~500k rows (fault: missing_index).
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
FROM generate_series(1, 500000);

CREATE INDEX orders_user_id_idx ON shop.orders (user_id, created_at DESC);

INSERT INTO ops.deploys (service, version, previous_version, config, actor, ts)
SELECT s, 'v1.0.0', NULL, '{}'::jsonb, 'bootstrap', now() - interval '3 days'
FROM unnest(ARRAY['gateway','auth','orders','inventory','payments','notifications','worker']) s;

INSERT INTO ops.flags (name, enabled, updated_by) VALUES
    ('new_pricing', false, 'bootstrap'),
    ('payments_fallback_provider', false, 'bootstrap'),
    ('inventory_request_coalescing', false, 'bootstrap');

ANALYZE;
