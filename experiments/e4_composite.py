from common import banner, bare, explain, index_info, log, prewarm, psql, save_plan, scalar, timed, write_csv

WEEK = "started_at >= '2025-06-02 00:00+00' AND started_at < '2025-06-09 00:00+00'"
HOUR = "started_at >= '2025-06-10 08:00+00' AND started_at < '2025-06-10 09:00+00'"
QUERIES = {
    "QA": f"SELECT count(*), sum(price_cents) FROM trip WHERE start_station_id = 100 AND {WEEK}",
    "QB": f"SELECT count(*), sum(price_cents) FROM trip WHERE start_station_id <= 50 AND {HOUR}",
    "QC": f"SELECT count(*), sum(price_cents) FROM trip WHERE {HOUR}",
}
INDEX_DDL = {
    "e4_s":  "CREATE INDEX e4_s  ON trip (start_station_id)",
    "e4_t":  "CREATE INDEX e4_t  ON trip (started_at)",
    "e4_st": "CREATE INDEX e4_st ON trip (start_station_id, started_at)",
    "e4_ts": "CREATE INDEX e4_ts ON trip (started_at, start_station_id)",
    "e4_rt": "CREATE INDEX e4_rt ON trip (rider_id, started_at)",
}
CONFIGS = [
    ("no index", []),
    ("(station)", ["e4_s"]),
    ("(time)", ["e4_t"]),
    ("(station) + (time)", ["e4_s", "e4_t"]),
    ("(station, time)", ["e4_st"]),
    ("(time, station)", ["e4_ts"]),
    ("(rider, time)", ["e4_rt"]),
]


def drop_all():
    psql("".join(f"DROP INDEX IF EXISTS {name};\n" for name in INDEX_DDL))


def main():
    bare()
    banner("Experiment 4 - composite indexes and column order")
    drop_all()
    counts = {k: int(scalar(q.replace("count(*), sum(price_cents)", "count(*)"))) for k, q in QUERIES.items()}
    log("  matching rows: " + ", ".join(f"{k}={v:,}" for k, v in counts.items()))
    prewarm("trip")
    out, sizes = [], []
    for label, idxs in CONFIGS:
        drop_all()
        for name in idxs:
            secs = timed(INDEX_DDL[name])
            info = index_info(name)
            sizes.append([name, INDEX_DDL[name].split(" ON ")[1], info["mb"], info["leaf_pages"],
                          info["levels_above_leaf"] + 1, round(secs, 1)])
        psql("ANALYZE trip;")
        prewarm(*idxs)
        for qname, q in QUERIES.items():
            if label == "(rider, time)" and qname != "QC":
                continue
            m = explain(q)
            shape = " > ".join(n for n in m.nodes if n != "Aggregate")
            out.append([label, qname, counts[qname], shape, "+".join(m.indexes), m.blocks,
                        round(m.ms, 3), m.index_searches, m.removed_by_filter])
            log(f"  {label:<20} {qname}: {m.blocks:>8,} blocks {m.ms:9.3f} ms  "
                f"searches={m.index_searches:<4} {shape}")
            tag = label.replace("(", "").replace(")", "").replace(", ", "_").replace(" + ", "_and_").replace(" ", "_")
            save_plan(f"e4_{qname}_{tag}", q, "", f"E4: {qname} with index set: {label}")
    write_csv("e4_composite", ["indexes", "query", "matching_rows", "plan", "indexes_used", "blocks",
                               "ms", "index_searches", "rows_removed_by_filter"], out)
    write_csv("e4_index_sizes", ["index", "definition", "mb", "leaf_pages", "levels", "build_s"], sizes)
    drop_all()


if __name__ == "__main__":
    main()
