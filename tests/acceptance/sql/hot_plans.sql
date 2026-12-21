-- The hot reads of the load profile and their plans, after a load run (tests/acceptance/run.sh load).
--   docker compose exec -T postgres psql -U payrecon -d payrecon -v ON_ERROR_STOP=1 < tests/acceptance/sql/hot_plans.sql
-- The statements are the SQL the repositories issue (shop/paymock infrastructure), with real ids of the stand: the
-- busiest account of the last run (the hot one), its newest top-up, order and the newest operator events. Locking
-- reads and writes run inside BEGIN ... ROLLBACK: nothing changes. Read only, the plans are what to look at:
-- a Seq Scan, "Rows Removed by Filter", or buffers far above the rows returned.
\pset pager off
\set QUIET on

\echo '== table scans since the stats reset: seq_scan against idx_scan'
SELECT schemaname, relname, seq_scan, seq_tup_read, idx_scan, n_live_tup
FROM pg_stat_user_tables
WHERE schemaname IN ('shop', 'paymock')
ORDER BY seq_tup_read DESC, relname;

-- The parameters: the account with the most entries, its newest top-up and order, a webhook event the shop took.
SELECT a.customer_id AS cid, a.id AS aid
FROM shop.ledger_entries AS l
JOIN shop.accounts AS a ON a.id = l.account_id
GROUP BY a.customer_id, a.id
ORDER BY count(*) DESC
LIMIT 1 \gset
SELECT id AS tid, idempotency_key AS tkey, operator_payment_id AS pid
FROM shop.top_ups WHERE customer_id = :'cid' ORDER BY id DESC LIMIT 1 \gset
SELECT id AS oid FROM shop.orders WHERE customer_id = :'cid' ORDER BY id DESC LIMIT 1 \gset
SELECT event_id AS eid FROM shop.webhook_events WHERE event_id IS NOT NULL ORDER BY id DESC LIMIT 1 \gset
\echo 'customer' :cid 'account' :aid 'top-up' :tid 'order' :oid 'event' :eid

\echo '== shop: the account under its lock (pay, credit) — uq_accounts_customer_id'
BEGIN;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM shop.accounts WHERE customer_id = :'cid' FOR NO KEY UPDATE OF accounts;
ROLLBACK;

\echo '== shop: the top-up of a key (create, its repeat) — uq_top_ups_customer_id_idempotency_key'
BEGIN;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
INSERT INTO shop.top_ups
SELECT * FROM shop.top_ups WHERE id = :'tid'
ON CONFLICT ON CONSTRAINT uq_top_ups_customer_id_idempotency_key DO NOTHING RETURNING id;
ROLLBACK;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM shop.top_ups WHERE customer_id = :'cid' AND idempotency_key = :'tkey';

\echo '== shop: the top-up under its lock (settle by webhook or reconciliation) — pk_top_ups'
BEGIN;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM shop.top_ups WHERE id = :'tid' FOR NO KEY UPDATE OF top_ups;
ROLLBACK;

\echo '== shop: the top-up of its owner (GET /top-ups/{id}, the drain polls it)'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM shop.top_ups WHERE id = :'tid' AND customer_id = :'cid';

\echo '== shop: the order of its owner under its lock (pay) — pk_orders'
BEGIN;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM shop.orders WHERE id = :'oid' AND customer_id = :'cid' FOR NO KEY UPDATE OF orders;
ROLLBACK;

\echo '== shop: a page of the ledger and its count (GET /account/ledger) — ix_ledger_entries_account_id_id'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT l.* FROM shop.ledger_entries AS l
JOIN shop.accounts AS a ON a.id = l.account_id
WHERE a.customer_id = :'cid'
ORDER BY l.id DESC LIMIT 20 OFFSET 0;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT count(*) FROM shop.ledger_entries AS l
JOIN shop.accounts AS a ON a.id = l.account_id
WHERE a.customer_id = :'cid';

\echo '== shop: a page of orders and of top-ups — ix_orders_customer_id_id, ix_top_ups_customer_id_id'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM shop.orders WHERE customer_id = :'cid' ORDER BY id DESC LIMIT 20 OFFSET 0;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT count(*) FROM shop.orders WHERE customer_id = :'cid';
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM shop.top_ups WHERE customer_id = :'cid' ORDER BY id DESC LIMIT 20 OFFSET 0;

\echo '== shop: the inbox mark of a repeated event (webhook) — pk_inbox'
BEGIN;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
INSERT INTO shop.inbox (consumer, event_id) VALUES ('operator-webhook', :'eid')
ON CONFLICT DO NOTHING RETURNING event_id;
ROLLBACK;

\echo '== shop: the webhook journal by event — ix_webhook_events_event_id'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM shop.webhook_events WHERE event_id = :'eid';

\echo '== paymock: the payment under its lock (confirm) — pk_payments'
BEGIN;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM paymock.payments WHERE id = :'pid' FOR NO KEY UPDATE OF payments;
ROLLBACK;

\echo '== paymock: the fault rule of a delivery — ix_fault_rules_payment_id and the rules of no payment'
BEGIN;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT * FROM paymock.fault_rules
WHERE is_deleted IS false
  AND (remaining IS NULL OR remaining > 0)
  AND (event_type IS NULL OR event_type = 'payment.succeeded')
  AND (payment_id IS NULL OR payment_id = :'pid')
ORDER BY payment_id IS NULL, event_type IS NULL, created_at, id
LIMIT 1
FOR NO KEY UPDATE OF fault_rules;
ROLLBACK;

\echo '== paymock: the claim of due deliveries (every second) — ix_webhook_deliveries_due'
BEGIN;
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
WITH due AS MATERIALIZED (
    SELECT id FROM paymock.webhook_deliveries
    WHERE status = 'scheduled' AND next_attempt_at <= now()
    ORDER BY next_attempt_at
    LIMIT 100
    FOR UPDATE SKIP LOCKED
)
UPDATE paymock.webhook_deliveries AS d SET next_attempt_at = now() + interval '30 seconds'
FROM due WHERE d.id = due.id
RETURNING d.id, d.attempt;
ROLLBACK;

\echo '== paymock: the deliveries of a payment (journal by payment_id) — ix_events_payment_id, ix_webhook_deliveries_event_id'
EXPLAIN (ANALYZE, BUFFERS, COSTS OFF)
SELECT d.* FROM paymock.webhook_deliveries AS d
JOIN paymock.events AS e ON e.id = d.event_id
WHERE e.payment_id = :'pid'
ORDER BY d.created_at DESC, d.id DESC LIMIT 100;
