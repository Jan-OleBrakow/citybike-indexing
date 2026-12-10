from common import ROOT, banner, explain, log, prewarm, psql, rows, save_plan, scalar, timed_wal, write_csv

NOW = "2026-11-01 00:00:00+00"
LIVE = "2026-10-31 17:30:00+00"
WORKLOAD = {
    "W1 rider: last 20 trips":
        "SELECT trip_id, started_at, ended_at, distance_m, price_cents FROM trip "
        "WHERE rider_id = 4242 ORDER BY started_at DESC LIMIT 20",
    "W2 login: rider by e-mail":
        "SELECT rider_id, full_name, membership FROM rider WHERE email = {email}",
    "W3 station board: 30 days, per day":
        "SELECT date_trunc('day', started_at) AS day, count(*), sum(price_cents) FROM trip "
        f"WHERE start_station_id = 100 AND started_at >= timestamptz '{NOW}' - interval '30 days' "
        "GROUP BY 1 ORDER BY 1",
    "W4 support: open issues, 7 days":
        "SELECT trip_id, rider_id, bike_id, started_at, status FROM trip "
        f"WHERE status IN ('disputed', 'lost') AND started_at >= timestamptz '{NOW}' - interval '7 days' "
        "ORDER BY started_at",
    "W5 finance: revenue of one month":
        "SELECT count(*), sum(price_cents) FROM trip "
        "WHERE started_at >= '2026-09-01 00:00+00' AND started_at < '2026-10-01 00:00+00'",
    "W6 live map: trips in progress":
        "SELECT trip_id, bike_id, start_station_id, started_at FROM trip "
        f"WHERE started_at <= '{LIVE}' AND started_at > timestamptz '{LIVE}' - interval '4 hours' "
        f"AND ended_at > '{LIVE}'",
    "W7 analyst: one week, any attributes":
        "SELECT count(*), avg(distance_m), avg(ended_at - started_at) FROM trip "
        "WHERE started_at >= '2026-09-07 00:00+00' AND started_at < '2026-09-14 00:00+00'",
}
W6_RANGE = ("SELECT trip_id, bike_id, start_station_id, started_at FROM trip "
            f"WHERE during @> timestamptz '{LIVE}'")

FINAL_SQL = (ROOT / "sql" / "03_final_indexes.sql").read_text(encoding="utf-8")
DROP_FINAL_SQL = (ROOT / "sql" / "04_drop_final_indexes.sql").read_text(encoding="utf-8")
EVERYTHING = [
    "CREATE UNIQUE INDEX ev_email ON rider (email)",
    "CREATE INDEX ev_rider_time ON trip (rider_id, started_at)",
    "CREATE INDEX ev_station_time ON trip (start_station_id, started_at) INCLUDE (price_cents)",
    "CREATE INDEX ev_status ON trip (status, started_at)",
    "CREATE INDEX ev_time ON trip (started_at)",
    "CREATE INDEX ev_during ON trip USING gist (during)",
    "CREATE INDEX ev_pos ON trip USING gist (start_pos)",
]
DROP_EVERYTHING = "".join(f"DROP INDEX IF EXISTS {d.split(' ON ')[0].split()[-1]};\n" for d in EVERYTHING)
COLS = ("trip_id, rider_id, bike_id, start_station_id, end_station_id, started_at, ended_at, "
        "distance_m, price_cents, status, start_pos")


def index_inventory() -> tuple[int, float]:
    r = rows("SELECT count(*), coalesce(sum(pg_relation_size(indexrelid)), 0) / 1048576.0 FROM pg_index "
             "WHERE indrelid IN ('trip'::regclass, 'rider'::regclass) AND NOT indisprimary")[0]
    return int(r[0]), round(float(r[1]), 1)


def write_test(design: str, ddl: list[str]) -> list:
    stmts = [d.replace(" ON trip ", " ON e9_trip ").replace("INDEX ", "INDEX e9w_", 1) for d in ddl if " ON trip " in d]
    psql("DROP TABLE IF EXISTS e9_trip, e9_src;\n"
         f"CREATE TABLE e9_src AS SELECT {COLS} FROM trip WHERE trip_id % 20 = 7;\n"
         "CREATE TABLE e9_trip (LIKE trip INCLUDING GENERATED);\n"
         f"INSERT INTO e9_trip ({COLS}) SELECT {COLS} FROM trip WHERE trip_id % 5 = 1;\n"
         "CREATE UNIQUE INDEX e9w_pk ON e9_trip (trip_id);\n"
         + "".join(s + ";\n" for s in stmts) + "SELECT pg_prewarm('e9_src');\nCHECKPOINT;\n")
    secs, wal = timed_wal(f"INSERT INTO e9_trip ({COLS}) SELECT {COLS} FROM e9_src")
    psql("DROP TABLE e9_trip, e9_src;")
    return [design, round(secs, 2), round(500_000 / secs), round(wal, 1)]


def read_test(design: str, out: list):
    n_idx, mb = index_inventory()
    email = scalar("SELECT quote_literal(email) FROM rider WHERE rider_id = 424242")
    for name, q in WORKLOAD.items():
        q = q.replace("{email}", email)
        if design == "everything" and name.startswith("W6"):
            q = W6_RANGE
        m = explain(q)
        shape = " > ".join(n for n in m.nodes if n not in ("Aggregate", "Result", "InitPlan"))
        out.append([design, n_idx, mb, name, shape, "+".join(dict.fromkeys(m.indexes)), m.blocks,
                    round(m.ms, 3), m.rows])
        log(f"  {design:<10} {name:<36} {m.blocks:>8,} blocks {m.ms:9.3f} ms  {shape[:70]}")
        save_plan(f"e9_{design}_{name[:2].lower()}", q, "", f"E9: {name} - design '{design}'")
    log(f"  {design:<10} secondary indexes: {n_idx}, {mb:,} MB")


def main():
    banner("Experiment 9 - final design vs. no indexes vs. an index for everything")
    reads, writes = [], []
    psql(DROP_FINAL_SQL + DROP_EVERYTHING + "ANALYZE trip; ANALYZE rider;")
    prewarm("trip", "rider", "trip_pkey", "rider_pkey")

    read_test("bare", reads)
    writes.append(write_test("bare", []))

    psql("".join(d + ";\n" for d in EVERYTHING) + "ANALYZE trip; ANALYZE rider;")
    read_test("everything", reads)
    writes.append(write_test("everything", EVERYTHING))
    psql(DROP_EVERYTHING)

    psql(FINAL_SQL)
    read_test("final", reads)
    final_trip_ddl = [" ".join(l for l in s.splitlines() if not l.strip().startswith("--")).strip()
                      for s in FINAL_SQL.split(";")]
    writes.append(write_test("final", [s for s in final_trip_ddl if s.startswith("CREATE INDEX")]))

    for w in writes:
        log(f"  {w[0]:<10} W8 append 500,000 trips: {w[1]:6.2f} s  {w[2]:>9,} rows/s  WAL {w[3]:7.1f} MB")
    write_csv("e9_workload_reads", ["design", "secondary_indexes", "index_mb", "query", "plan",
                                    "indexes_used", "blocks", "ms", "rows"], reads)
    write_csv("e9_workload_writes", ["design", "seconds", "rows_per_second", "wal_mb"], writes)
    sizes = rows("SELECT c.relname, am.amname, pg_relation_size(c.oid) / 1024, "
                 "pg_get_indexdef(c.oid) FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
                 "JOIN pg_am am ON am.oid = c.relam WHERE i.indrelid IN ('trip'::regclass, 'rider'::regclass) "
                 "ORDER BY i.indrelid, c.relname")
    write_csv("e9_final_indexes", ["index", "method", "size_kb", "definition"], sizes)
    log("  the database is left with the final design applied")


if __name__ == "__main__":
    main()
