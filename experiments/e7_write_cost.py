from common import banner, bare, index_info, log, psql, scalar, timed_wal, write_csv

COLS = ("trip_id, rider_id, bike_id, start_station_id, end_station_id, started_at, ended_at, "
        "distance_m, price_cents, status, start_pos")
INDEXES = [
    ("B+-tree (trip_id) unique", "CREATE UNIQUE INDEX e7_i1 ON e7_trip (trip_id)"),
    ("B+-tree (rider_id, started_at)", "CREATE INDEX e7_i2 ON e7_trip (rider_id, started_at)"),
    ("B+-tree (start_station_id, started_at)", "CREATE INDEX e7_i3 ON e7_trip (start_station_id, started_at)"),
    ("B+-tree (bike_id)", "CREATE INDEX e7_i4 ON e7_trip (bike_id)"),
    ("B+-tree (distance_m)", "CREATE INDEX e7_i5 ON e7_trip (distance_m)"),
    ("GiST (start_pos)", "CREATE INDEX e7_i6 ON e7_trip USING gist (start_pos)"),
    ("GiST (during)", "CREATE INDEX e7_i7 ON e7_trip USING gist (during)"),
]
N_INSERT = 500_000
N_BULK = 2_000_000


def part_a():
    banner(f"Experiment 7A - inserting {N_INSERT:,} rows into a table with k indexes")
    psql(f"""
        DROP TABLE IF EXISTS e7_trip, e7_src;
        CREATE TABLE e7_src AS SELECT {COLS} FROM trip WHERE trip_id % 20 = 7;
        CREATE TABLE e7_trip (LIKE trip INCLUDING GENERATED);
        VACUUM (ANALYZE) e7_src;
        SELECT pg_prewarm('e7_src');
    """)
    out, base = [], None
    for k in range(len(INDEXES) + 1):
        psql("DROP TABLE e7_trip; CREATE TABLE e7_trip (LIKE trip INCLUDING GENERATED);\n"
             f"INSERT INTO e7_trip ({COLS}) SELECT {COLS} FROM trip WHERE trip_id % 5 = 1;\n"
             + "".join(ddl + ";\n" for _, ddl in INDEXES[:k]) + "CHECKPOINT;\n")
        secs, wal = timed_wal(f"INSERT INTO e7_trip ({COLS}) SELECT {COLS} FROM e7_src")
        base = base or secs
        added = INDEXES[k - 1][0] if k else "(no index)"
        out.append([k, added, round(secs, 2), round(N_INSERT / secs), round(wal, 1), round(secs / base, 2)])
        log(f"  k={k}  + {added:<40} {secs:6.2f} s  {N_INSERT / secs:>9,.0f} rows/s  WAL {wal:7.1f} MB  x{secs / base:.2f}")
    write_csv("e7a_insert_cost", ["indexes", "last_index_added", "seconds", "rows_per_second",
                                  "wal_mb", "slowdown_vs_no_index"], out)
    psql("DROP TABLE e7_trip, e7_src;")


def part_b():
    banner(f"Experiment 7B - five ways to load {N_BULK:,} rows with one B+-tree")
    psql(f"""
        DROP TABLE IF EXISTS e7_bulk, e7_bsrc;
        CREATE TABLE e7_bsrc AS
            SELECT trip_id AS k, rider_id, price_cents FROM trip WHERE trip_id <= {N_BULK} ORDER BY random();
        VACUUM (ANALYZE) e7_bsrc;
        SELECT pg_prewarm('e7_bsrc');
    """)
    strategies = [
        ("index first, rows inserted in random key order", True, ""),
        ("index first, rows inserted in ascending key order", True, "ORDER BY k"),
        ("index first, rows inserted in descending key order", True, "ORDER BY k DESC"),
        ("load first, then CREATE INDEX (bottom-up build)", False, ""),
        ("load sorted, then CREATE INDEX", False, "ORDER BY k"),
    ]
    out = []
    for label, index_first, order in strategies:
        psql("DROP TABLE IF EXISTS e7_bulk; CREATE TABLE e7_bulk (k bigint, rider_id integer, price_cents integer);"
             + ("CREATE INDEX e7_bulk_k ON e7_bulk (k);" if index_first else "") + "CHECKPOINT;")
        secs, wal = timed_wal(f"INSERT INTO e7_bulk SELECT * FROM e7_bsrc {order}")
        if not index_first:
            s2, w2 = timed_wal("CREATE INDEX e7_bulk_k ON e7_bulk (k)")
            secs, wal = secs + s2, wal + w2
        info = index_info("e7_bulk_k")
        out.append([label, round(secs, 2), round(wal, 1), info["mb"], info["leaf_pages"],
                    info["leaf_density"], info["levels_above_leaf"] + 1])
        log(f"  {label:<52} {secs:6.2f} s  WAL {wal:7.1f} MB  index {info['mb']:>5} MB  "
            f"leaf fill {info['leaf_density']:5.1f} %  leaves {info['leaf_pages']:,}")
    write_csv("e7b_bulk_load", ["strategy", "seconds", "wal_mb", "index_mb", "leaf_pages",
                                "leaf_fill_pct", "levels"], out)
    psql("DROP TABLE e7_bulk, e7_bsrc;")


def main():
    bare()
    part_a()
    part_b()


if __name__ == "__main__":
    main()
