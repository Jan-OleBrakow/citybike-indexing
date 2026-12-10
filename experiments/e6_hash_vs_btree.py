from common import (banner, bare, explain, index_info, log, prewarm, psql, rows, save_plan, timed,
                    write_csv)

PROBES = 10_000
NL_ONLY = ("SET enable_hashjoin = off; SET enable_mergejoin = off; SET enable_seqscan = off; "
           "SET enable_bitmapscan = off; SET enable_indexonlyscan = off; SET enable_material = off; "
           "SET enable_memoize = off;\n")

KEYS = [
    ("e6_t", "trip_id", "unique bigint, 10^7 rows"),
    ("e6_t", "rider_id", "integer, ~13 rows per value (skewed), 10^7 rows"),
    ("rider", "email", "unique 30-char string, 10^6 rows"),
]
# small tables only, the build time grows quadratically
SKEW_SIZES = [50_000, 100_000, 200_000, 400_000]
PROBE_SQL = {
    ("e6_t", "trip_id"): "SELECT (1 + floor(random() * 10000000))::bigint AS k FROM generate_series(1, {n})",
    ("rider", "email"): "SELECT email AS k FROM rider WHERE rider_id IN "
                        "(SELECT (1 + floor(random() * 1000000))::int FROM generate_series(1, {n}))",
}


def hash_shape(index: str) -> dict:
    r = rows(f"SELECT bucket_pages, overflow_pages, live_items, free_percent FROM pgstathashindex('{index}')")[0]
    return {"bucket_pages": int(r[0]), "overflow_pages": int(r[1]), "free_percent": round(float(r[3]), 1)}


def main():
    bare()
    banner("Experiment 6A - build time and size")
    psql("""
        DROP TABLE IF EXISTS e6_t;
        CREATE TABLE e6_t AS SELECT trip_id, rider_id, status, price_cents FROM trip;
        VACUUM (ANALYZE) e6_t;
        DROP INDEX IF EXISTS e6_idx;
    """)
    prewarm("e6_t", "rider")
    build, lookup = [], []
    for table, col, desc in KEYS:
        for method in ("btree", "hash"):
            psql("DROP INDEX IF EXISTS e6_idx;")
            secs = timed(f"CREATE INDEX e6_idx ON {table} USING {method} ({col})")
            psql(f"ANALYZE {table};")
            prewarm("e6_idx")
            info = index_info("e6_idx")
            shape = hash_shape("e6_idx") if method == "hash" else {}
            build.append([desc, f"{table}.{col}", method, round(secs, 1), info["mb"],
                          info.get("levels_above_leaf", -1) + 1 if method == "btree" else "",
                          info.get("leaf_pages", ""), shape.get("bucket_pages", ""),
                          shape.get("overflow_pages", ""), shape.get("free_percent", "")])
            extra = (f"levels={info['levels_above_leaf'] + 1}" if method == "btree" else
                     f"buckets={shape['bucket_pages']:,} overflow pages={shape['overflow_pages']:,} "
                     f"free={shape['free_percent']}%")
            log(f"  {desc:<50} {method:<5} build {secs:6.1f} s  {info['mb']:>7} MB  {extra}")

            if (table, col) in PROBE_SQL:
                setup = (f"CREATE TEMP TABLE probe AS {PROBE_SQL[(table, col)].format(n=PROBES)}; "
                         f"ANALYZE probe;\n" + NL_ONLY)
                q = f"SELECT count(t.*) FROM probe p JOIN {table} t ON t.{col} = p.k"
                m = explain(q, setup)
                found = m.plan["Plan"]["Plans"][0]["Actual Rows"]
                lookup.append([f"{table}.{col}", method, PROBES, round(m.blocks / PROBES, 2),
                               round(m.ms * 1000 / PROBES, 2), "+".join(m.indexes)])
                log(f"      lookups: {m.blocks / PROBES:5.2f} blocks, {m.ms * 1000 / PROBES:5.2f} us per lookup"
                    f" ({'+'.join(m.indexes)})")

    banner("Experiment 6A' - skew: an attribute with only 4 distinct values (status)")
    skew = []
    for n in SKEW_SIZES:
        psql(f"""
            DROP TABLE IF EXISTS e6_skew;
            CREATE TABLE e6_skew AS SELECT trip_id, status, price_cents FROM trip WHERE trip_id <= {n};
            VACUUM (ANALYZE) e6_skew;
        """)
        for method, col in (("btree", "status"), ("hash", "status"), ("hash", "trip_id")):
            psql("DROP INDEX IF EXISTS e6_sk;")
            secs = timed(f"CREATE INDEX e6_sk ON e6_skew USING {method} ({col})",
                         "SET statement_timeout = '10min';\n")
            info = index_info("e6_sk")
            shape = hash_shape("e6_sk") if method == "hash" else {}
            blocks = ""
            if col == "status":
                m = explain("SELECT count(*), sum(price_cents) FROM e6_skew WHERE status = 'lost'",
                            "SET enable_seqscan = off;\n")
                blocks = m.blocks
            skew.append([n, col, method, round(secs, 3), info["mb"], shape.get("bucket_pages", ""),
                         shape.get("overflow_pages", ""), shape.get("free_percent", ""), blocks])
            log(f"  n={n:>7,} {method:<5} on {col:<8} build {secs:7.3f} s  {info['mb']:>5} MB  "
                f"overflow pages={shape.get('overflow_pages', '-')}  status='lost' query: {blocks} blocks")
    write_csv("e6_skew", ["rows", "column", "method", "build_s", "index_mb", "hash_bucket_pages",
                          "hash_overflow_pages", "hash_free_percent", "blocks_for_status_lost"], skew)
    psql("DROP TABLE IF EXISTS e6_skew;")

    banner("Experiment 6C - what the hash index cannot do")
    caps = []
    tests = [
        ("point  email = c", "SELECT * FROM rider WHERE email = (SELECT email FROM rider WHERE rider_id = 424242)"),
        ("range  'abc' <= email < 'abd'", "SELECT count(*) FROM rider WHERE email >= 'abc' AND email < 'abd'"),
        ("order  ORDER BY email LIMIT 10", "SELECT email FROM rider ORDER BY email LIMIT 10"),
        ("min    min(email)", "SELECT min(email) FROM rider"),
    ]
    for method in ("btree", "hash"):
        psql(f"DROP INDEX IF EXISTS e6_idx; CREATE INDEX e6_idx ON rider USING {method} (email); ANALYZE rider;")
        prewarm("e6_idx")
        for label, q in tests:
            m = explain(q)
            uses = "e6_idx" in m.indexes
            caps.append([label, method, "yes" if uses else "no", m.access, m.blocks, round(m.ms, 3)])
            log(f"  {method:<5} {label:<32} index used: {'yes' if uses else 'no ':<3} "
                f"{m.access:<16} {m.blocks:>6,} blocks {m.ms:8.3f} ms")
            if label.startswith("range"):
                save_plan(f"e6_range_{method}", q, "", f"E6: range query with only a {method} index on email")
    try:
        psql("DROP INDEX IF EXISTS e6_u; CREATE UNIQUE INDEX e6_u ON rider USING hash (email);")
        unique_msg = "accepted"
    except RuntimeError as e:
        unique_msg = [l for l in str(e).splitlines() if "ERROR" in l][0].strip()
    caps.append(["CREATE UNIQUE INDEX ... USING hash", "hash", "no", unique_msg, "", ""])
    log(f"  hash  unique index: {unique_msg}")

    write_csv("e6_build", ["key", "column", "method", "build_s", "index_mb", "btree_levels",
                           "btree_leaf_pages", "hash_bucket_pages", "hash_overflow_pages",
                           "hash_free_percent"], build)
    write_csv("e6_lookup", ["column", "method", "lookups", "blocks_per_lookup", "us_per_lookup", "index_used"], lookup)
    write_csv("e6_capabilities", ["operation", "index", "index_used", "plan_or_message", "blocks", "ms"], caps)
    psql("DROP INDEX IF EXISTS e6_idx; DROP INDEX IF EXISTS e6_u; DROP TABLE e6_t;")


if __name__ == "__main__":
    main()
