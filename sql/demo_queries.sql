SET max_parallel_workers_per_gather = 0;
SET jit = off;

SELECT c.relname, c.relkind, am.amname AS method, pg_size_pretty(pg_relation_size(c.oid)) AS size
FROM pg_class c LEFT JOIN pg_am am ON am.oid = c.relam
WHERE c.relnamespace = 'public'::regnamespace AND c.relkind IN ('r', 'i')
ORDER BY c.relkind DESC, pg_relation_size(c.oid) DESC;

SELECT level, fastroot FROM bt_metap('trip_pkey');
SELECT tree_level, internal_pages, leaf_pages, avg_leaf_density FROM pgstatindex('trip_pkey');
EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM trip WHERE trip_id = 5000000;

BEGIN;
SET LOCAL enable_indexscan = off; SET LOCAL enable_bitmapscan = off;
EXPLAIN (ANALYZE, BUFFERS) SELECT * FROM trip WHERE trip_id = 5000000;
ROLLBACK;

EXPLAIN (ANALYZE, BUFFERS)
SELECT trip_id, started_at, ended_at, distance_m, price_cents
FROM trip WHERE rider_id = 4242 ORDER BY started_at DESC LIMIT 20;

EXPLAIN (ANALYZE, BUFFERS)
SELECT date_trunc('day', started_at) AS day, count(*), sum(price_cents)
FROM trip
WHERE start_station_id = 100 AND started_at >= timestamptz '2026-11-01' - interval '30 days'
GROUP BY 1 ORDER BY 1;

EXPLAIN (ANALYZE, BUFFERS)
SELECT count(*), sum(price_cents) FROM trip
WHERE started_at >= '2026-09-01 00:00+00' AND started_at < '2026-10-01 00:00+00';

EXPLAIN (ANALYZE, BUFFERS)
SELECT trip_id, rider_id, bike_id, started_at, status FROM trip
WHERE status IN ('disputed', 'lost') AND started_at >= timestamptz '2026-11-01' - interval '7 days'
ORDER BY started_at;

EXPLAIN (ANALYZE, BUFFERS)
SELECT count(*), avg(distance_m), avg(ended_at - started_at) FROM trip
WHERE started_at >= '2026-09-07 00:00+00' AND started_at < '2026-09-14 00:00+00';

EXPLAIN (ANALYZE, BUFFERS) SELECT avg(distance_m) FROM trip WHERE start_station_id = 1;
EXPLAIN (ANALYZE, BUFFERS) SELECT avg(distance_m) FROM trip WHERE start_station_id = 500;

SELECT attname, n_distinct, correlation, most_common_vals::text::varchar(60) AS most_common
FROM pg_stats WHERE tablename = 'trip' ORDER BY attname;
