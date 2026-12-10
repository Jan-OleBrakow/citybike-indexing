from common import banner, bare, explain, index_info, log, prewarm, psql, save_plan, timed, write_csv

JUNE = "started_at >= '2025-06-01 00:00+00' AND started_at < '2025-07-01 00:00+00'"
Q1 = f"SELECT sum(price_cents) FROM trip WHERE start_station_id = 100 AND {JUNE}"
Q2 = "SELECT sum(price_cents) FROM trip WHERE start_station_id = 100"
VARIANTS = [
    ("plain", "CREATE INDEX e5_idx ON trip (start_station_id, started_at)"),
    ("include", "CREATE INDEX e5_idx ON trip (start_station_id, started_at) INCLUDE (price_cents)"),
    ("key3", "CREATE INDEX e5_idx ON trip (start_station_id, started_at, price_cents)"),
]


def main():
    bare()
    banner("Experiment 5 - covering index / index-only scan")
    psql("DROP INDEX IF EXISTS e5_idx; VACUUM trip;")
    prewarm("trip")
    out = []
    for name, ddl in VARIANTS:
        psql("DROP INDEX IF EXISTS e5_idx;")
        secs = timed(ddl)
        psql("ANALYZE trip;")
        prewarm("e5_idx")
        info = index_info("e5_idx")
        for qname, q in (("Q1 one month", Q1), ("Q2 two years", Q2)):
            m = explain(q)
            out.append([name, ddl.split(" ON trip ")[1], info["mb"], info["leaf_pages"],
                        info["internal_pages"], round(secs, 1), qname, m.scan_rows,
                        m.access, m.blocks, round(m.ms, 3), m.heap_fetches])
            log(f"  {name:<8} {info['mb']:>6} MB ({info['internal_pages']} inner pages)  {qname}: "
                f"{m.access:<16} {m.blocks:>7,} blocks {m.ms:8.3f} ms  heap fetches={m.heap_fetches}")
            save_plan(f"e5_{name}_{qname[:2].lower()}", q, "", f"E5: {qname}, index variant '{name}'")

    banner("Experiment 5B - index-only scan and the visibility map")
    psql("DROP INDEX IF EXISTS e5_idx;" + VARIANTS[1][1] + "; VACUUM (ANALYZE) trip;")
    prewarm("e5_idx")
    steps = []
    m = explain(Q1)
    steps.append(["after VACUUM", m.access, m.blocks, round(m.ms, 3), m.heap_fetches])
    psql(f"BEGIN; UPDATE trip SET price_cents = price_cents + 1 WHERE start_station_id = 100 AND {JUNE}; ROLLBACK;")
    m = explain(Q1)
    steps.append(["after a rolled-back UPDATE of the same rows", m.access, m.blocks, round(m.ms, 3), m.heap_fetches])
    save_plan("e5_after_update", Q1, "", "E5B: covering index, but the heap pages are no longer all-visible")
    secs = timed("VACUUM trip")
    m = explain(Q1)
    steps.append([f"after VACUUM again ({secs * 1000:.0f} ms)", m.access, m.blocks, round(m.ms, 3), m.heap_fetches])
    for s in steps:
        log(f"  {s[0]:<46} {s[1]:<16} {s[2]:>6,} blocks {s[3]:8.3f} ms  heap fetches={s[4]}")
    write_csv("e5_covering", ["variant", "definition", "index_mb", "leaf_pages", "internal_pages",
                              "build_s", "query", "matching_rows", "plan", "blocks", "ms", "heap_fetches"], out)
    write_csv("e5_visibility", ["state", "plan", "blocks", "ms", "heap_fetches"], steps)
    psql("DROP INDEX e5_idx;")


if __name__ == "__main__":
    main()
