from common import (ONLY_BITMAPSCAN, ONLY_INDEXSCAN, banner, bare, explain, log, prewarm, psql, rows, save_plan,
                    scalar, table_stats, timed, write_csv)

STATIONS = [500, 100, 10, 1]
DAY = ("2025-06-10 00:00:00+00", "2025-06-11 00:00:00+00")


def measure(table: str, label: str, out: list):
    n_r, b_r = table_stats(table)
    rows_per_block = n_r / b_r
    corr = dict((r[0], float(r[1])) for r in rows(
        f"SELECT attname, correlation FROM pg_stats WHERE tablename = '{table}' "
        f"AND attname IN ('start_station_id', 'started_at')"))
    for st in STATIONS:
        q = f"SELECT count(*), sum(price_cents) FROM {table} WHERE start_station_id = {st}"
        m = explain(q)
        f = explain(q, ONLY_INDEXSCAN)
        d = explain(q, ONLY_BITMAPSCAN)
        out.append([label, f"start_station_id = {st}", int(scalar(
            f"SELECT count(*) FROM {table} WHERE start_station_id = {st}")),
            round(corr["start_station_id"], 3), m.access, m.blocks, round(m.ms, 2),
            f.blocks, round(f.ms, 2), d.blocks, round(d.ms, 2), round(rows_per_block, 1)])
        log(f"  {label:<26} station {st:>3}: {out[-1][2]:>8,} rows | optimizer: {m.access:<17} "
            f"{m.ms:8.2f} ms | index scan: {f.blocks:>8,} accesses {f.ms:8.2f} ms | "
            f"distinct blocks: {d.blocks:>8,} ({d.ms:.2f} ms)")
        if st == 100:
            save_plan(f"e3_station100_{table}", q, "", f"E3: all trips from station 100, table {table} ({label})")
    q = (f"SELECT count(*), sum(price_cents) FROM {table} "
         f"WHERE started_at >= '{DAY[0]}' AND started_at < '{DAY[1]}'")
    m = explain(q)
    f = explain(q, ONLY_INDEXSCAN)
    d = explain(q, ONLY_BITMAPSCAN)
    n = int(scalar(f"SELECT count(*) FROM {table} WHERE started_at >= '{DAY[0]}' AND started_at < '{DAY[1]}'"))
    out.append([label, "started_at within one day", n, round(corr["started_at"], 3), m.access,
                m.blocks, round(m.ms, 2), f.blocks, round(f.ms, 2), d.blocks, round(d.ms, 2),
                round(rows_per_block, 1)])
    log(f"  {label:<26} one day    : {n:>8,} rows | optimizer: {m.access:<17} "
        f"{m.ms:8.2f} ms | index scan: {f.blocks:>8,} accesses {f.ms:8.2f} ms | "
        f"distinct blocks: {d.blocks:>8,} ({d.ms:.2f} ms)")


def main():
    bare()
    banner("Experiment 3 - clustering vs. non-clustering index")
    psql("DROP TABLE IF EXISTS trip_by_station; DROP INDEX IF EXISTS e3_trip_station, e3_trip_time;")
    t_copy = timed("CREATE TABLE trip_by_station AS SELECT * FROM trip ORDER BY start_station_id, started_at")
    psql("""
        CREATE INDEX e3_trip_station ON trip (start_station_id);
        CREATE INDEX e3_trip_time    ON trip (started_at);
        CREATE INDEX e3_tbs_station  ON trip_by_station (start_station_id);
        CREATE INDEX e3_tbs_time     ON trip_by_station (started_at);
        VACUUM (ANALYZE) trip_by_station;
        ANALYZE trip;
    """)
    prewarm("trip", "trip_by_station", "e3_trip_station", "e3_trip_time", "e3_tbs_station", "e3_tbs_time")
    log(f"  sorted copy of trip created in {t_copy:.1f} s")

    out = []
    measure("trip", "file in time order", out)
    measure("trip_by_station", "file in station order", out)

    psql("""
        INSERT INTO trip_by_station (trip_id, rider_id, bike_id, start_station_id, end_station_id,
                                     started_at, ended_at, during, distance_m, price_cents, status, start_pos)
            SELECT trip_id + 100000000, rider_id, bike_id, start_station_id, end_station_id,
                   started_at, ended_at, during, distance_m, price_cents, status, start_pos
            FROM trip TABLESAMPLE BERNOULLI (2) REPEATABLE (7);
        VACUUM (ANALYZE) trip_by_station;
    """)
    prewarm("trip_by_station", "e3_tbs_station", "e3_tbs_time")
    measure("trip_by_station", "station order + 2% inserts", out)

    write_csv("e3_clustering",
              ["file", "predicate", "matching_rows", "correlation", "optimizer_choice",
               "blocks", "ms", "index_scan_buffer_accesses", "index_scan_ms",
               "distinct_blocks", "bitmap_scan_ms", "rows_per_block"], out)
    psql("DROP TABLE trip_by_station; DROP INDEX e3_trip_station, e3_trip_time;")


if __name__ == "__main__":
    main()
