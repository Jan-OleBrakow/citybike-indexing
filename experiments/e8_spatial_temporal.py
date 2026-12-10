from common import (banner, bare, explain, index_info, log, prewarm, psql, rows, save_plan, scalar,
                    timed, write_csv)

T = "2025-06-10 08:30:00+00"
DAY = "started_at >= '2025-06-10 00:00+00' AND started_at < '2025-06-11 00:00+00'"


def drop(*names):
    psql("".join(f"DROP INDEX IF EXISTS {n};\n" for n in names))


def part_a():
    banner("Experiment 8A - spatial: B+-tree vs. R-tree vs. quadtree vs. k-d tree")
    x, y = (float(v) for v in rows("SELECT location[0], location[1] FROM station WHERE station_id = 250")[0])
    x1, x2, y1, y2 = x - 0.0005, x + 0.0005, y - 0.0003, y + 0.0003
    box_q = f"SELECT count(*), sum(price_cents) FROM trip WHERE start_pos <@ box '(({x1},{y1}),({x2},{y2}))'"
    xy_q = (f"SELECT count(*), sum(price_cents) FROM trip WHERE start_pos[0] BETWEEN {x1} AND {x2} "
            f"AND start_pos[1] BETWEEN {y1} AND {y2}")
    knn_q = f"SELECT trip_id FROM trip ORDER BY start_pos <-> point '({x},{y})' LIMIT 10"
    n_box = int(scalar(box_q.replace("count(*), sum(price_cents)", "count(*)")))
    n_strip = int(scalar(f"SELECT count(*) FROM trip WHERE start_pos[0] BETWEEN {x1} AND {x2}"))
    log(f"  box holds {n_box:,} trips; the vertical strip x1..x2 holds {n_strip:,} trips")

    variants = [
        ("no index", None, box_q),
        ("B+-tree on (x, y)", "CREATE INDEX e8_sp ON trip ((start_pos[0]), (start_pos[1]))", xy_q),
        ("GiST (R-tree)", "CREATE INDEX e8_sp ON trip USING gist (start_pos)", box_q),
        ("SP-GiST quadtree", "CREATE INDEX e8_sp ON trip USING spgist (start_pos quad_point_ops)", box_q),
        ("SP-GiST k-d tree", "CREATE INDEX e8_sp ON trip USING spgist (start_pos kd_point_ops)", box_q),
    ]
    out = []
    prewarm("trip")
    for label, ddl, q in variants:
        drop("e8_sp")
        secs, mb = 0.0, 0.0
        if ddl:
            secs = timed(ddl)
            psql("ANALYZE trip;")
            prewarm("e8_sp")
            mb = index_info("e8_sp")["mb"]
        b = explain(q)
        k = explain(knn_q, runs=3)
        out.append([label, round(secs, 1), mb, n_box, b.access, b.blocks, round(b.ms, 3),
                    b.removed_by_filter, k.access if "e8_sp" in k.indexes else "Seq Scan + top-N sort",
                    k.blocks, round(k.ms, 3)])
        log(f"  {label:<20} build {secs:6.1f} s {mb:>7} MB | box: {b.access:<17} {b.blocks:>8,} blocks "
            f"{b.ms:9.3f} ms | 10-NN: {out[-1][8]:<22} {k.blocks:>8,} blocks {k.ms:9.3f} ms")
        tag = label.split()[0].lower().replace("+", "p").replace("-", "") + ("_" + label.split()[1].strip("()") if ddl else "")
        save_plan(f"e8_box_{tag.replace(',', '').replace('(', '')}", q, "", f"E8A: box query, {label}")
    save_plan("e8_knn_last_variant", knn_q, "", "E8A: 10 nearest neighbours through the k-d tree")
    write_csv("e8a_spatial", ["index", "build_s", "index_mb", "rows_in_box", "box_plan", "box_blocks",
                              "box_ms", "box_rows_removed_by_filter", "knn_plan", "knn_blocks", "knn_ms"], out)
    drop("e8_sp")


def part_b():
    banner("Experiment 8B - temporal: trips in progress at one instant")
    q_range = f"SELECT count(*), sum(price_cents) FROM trip WHERE during @> timestamptz '{T}'"
    q_cols = f"SELECT count(*), sum(price_cents) FROM trip WHERE started_at <= '{T}' AND ended_at > '{T}'"
    max_dur = scalar("SELECT date_trunc('hour', max(ended_at - started_at)) + interval '1 hour' FROM trip")
    q_bound = q_cols + f" AND started_at > timestamptz '{T}' - interval '{max_dur}'"
    n = int(scalar(q_range.replace("count(*), sum(price_cents)", "count(*)")))
    log(f"  {n} trips in progress at {T}; longest trip is shorter than {max_dur}")
    variants = [
        ("no index", None, q_cols),
        ("B+-tree (started_at)", "CREATE INDEX e8_tm ON trip (started_at)", q_cols),
        ("B+-tree (started_at, ended_at)", "CREATE INDEX e8_tm ON trip (started_at, ended_at)", q_cols),
        ("B+-tree (started_at) + bounded rewrite", "CREATE INDEX e8_tm ON trip (started_at)", q_bound),
        ("GiST on the interval (during)", "CREATE INDEX e8_tm ON trip USING gist (during)", q_range),
    ]
    out = []
    for label, ddl, q in variants:
        drop("e8_tm")
        secs, mb = 0.0, 0.0
        if ddl:
            secs = timed(ddl)
            psql("ANALYZE trip;")
            prewarm("e8_tm")
            mb = index_info("e8_tm")["mb"]
        m = explain(q)
        out.append([label, round(secs, 1), mb, n, m.access, m.blocks, round(m.ms, 3), m.scan_est_rows])
        log(f"  {label:<40} build {secs:6.1f} s {mb:>7} MB | {m.access:<17} {m.blocks:>8,} blocks "
            f"{m.ms:9.3f} ms (optimizer expected {m.scan_est_rows:,} rows)")
        save_plan("e8_temporal_" + "".join(c if c.isalnum() else "_" for c in label.lower())[:40], q, "", f"E8B: {label}")
    write_csv("e8b_temporal", ["index", "build_s", "index_mb", "matching_rows", "plan", "blocks", "ms",
                               "optimizer_estimated_rows"], out)
    drop("e8_tm")


def part_c():
    banner("Experiment 8C - sparse index: BRIN vs. B+-tree")
    q_day = f"SELECT count(*), sum(price_cents) FROM trip WHERE {DAY}"
    q_st = "SELECT count(*), sum(price_cents) FROM trip WHERE start_station_id = 100"
    variants = [
        ("B+-tree (started_at)", "CREATE INDEX e8_br ON trip (started_at)", q_day, "one day"),
        ("BRIN (started_at)", "CREATE INDEX e8_br ON trip USING brin (started_at)", q_day, "one day"),
        ("BRIN (started_at), 16 blocks per range",
         "CREATE INDEX e8_br ON trip USING brin (started_at) WITH (pages_per_range = 16)", q_day, "one day"),
        ("B+-tree (start_station_id)", "CREATE INDEX e8_br ON trip (start_station_id)", q_st, "station 100"),
        ("BRIN (start_station_id)", "CREATE INDEX e8_br ON trip USING brin (start_station_id)", q_st, "station 100"),
    ]
    out = []
    for label, ddl, q, what in variants:
        drop("e8_br")
        secs = timed(ddl)
        psql("ANALYZE trip;")
        prewarm("e8_br")
        size_kb = int(scalar("SELECT pg_relation_size('e8_br') / 1024"))
        m = explain(q)
        forced = explain(q, "SET enable_seqscan = off;\n")
        out.append([label, round(secs, 2), size_kb, what, m.access, m.blocks, round(m.ms, 3),
                    forced.access, forced.blocks, round(forced.ms, 3)])
        log(f"  {label:<40} build {secs:5.2f} s {size_kb:>8,} kB | {what}: {m.access:<17} {m.blocks:>8,} blocks "
            f"{m.ms:8.3f} ms | index forced: {forced.blocks:>8,} blocks {forced.ms:8.3f} ms")
        save_plan("e8_brin_" + "".join(c if c.isalnum() else "_" for c in label.lower())[:40], q,
                  "SET enable_seqscan = off;\n", f"E8C: {label}, {what}")
    write_csv("e8c_brin", ["index", "build_s", "index_kb", "query", "optimizer_plan", "blocks", "ms",
                           "forced_index_plan", "forced_blocks", "forced_ms"], out)
    drop("e8_br")


def main():
    bare()
    part_a()
    part_b()
    part_c()


if __name__ == "__main__":
    main()
