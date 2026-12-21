-- Customers of one run (D-0023): N pairs customer + USD account with a zero balance and no ledger entries (I1 holds).
-- Parameters (psycopg): prefix — the run's name prefix, count — how many. Returns the new customers' id and name.
WITH c AS (
    INSERT INTO shop.customers (id, name)
    SELECT uuidv7(), %(prefix)s::text || ' #' || g
    FROM generate_series(1, %(count)s::int) AS g
    RETURNING id, name
),
a AS (
    INSERT INTO shop.accounts (id, customer_id, currency, balance)
    SELECT uuidv7(), id, 'USD', 0.00
    FROM c
)
SELECT id, name FROM c ORDER BY id
