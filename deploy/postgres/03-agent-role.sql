-- Read-only role for the agent (DESIGN I1). It can read the ops ledger and
-- pg_stat_activity/pg_locks, and nothing it can write.
CREATE ROLE pager_ro LOGIN PASSWORD 'pager_ro' NOSUPERUSER NOCREATEDB NOCREATEROLE;
GRANT pg_read_all_stats TO pager_ro;
GRANT CONNECT ON DATABASE shop TO pager_ro;
GRANT USAGE ON SCHEMA ops TO pager_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA ops TO pager_ro;
ALTER ROLE pager_ro SET default_transaction_read_only = on;
ALTER ROLE pager_ro SET statement_timeout = '5s';
