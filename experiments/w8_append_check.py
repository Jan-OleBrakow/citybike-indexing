from statistics import median

from common import banner, log, psql, timed_wal, write_csv
from e9_final_design import COLS, EVERYTHING, FINAL_SQL

RUNS = 3
OLD = "trip_id > 7500000 AND trip_id <= 9500000"
NEW = "trip_id > 9500000"


def final_indexes() -> list[str]:
    plain = "\n".join(l for l in FINAL_SQL.splitlines() if not l.strip().startswith("--"))
    return [s.strip() for s in plain.split(";") if s.strip().startswith("CREATE INDEX")]


def append(ddl: list[str]) -> tuple[float, float]:
    indexes = [d.replace(" ON trip ", " ON w8_trip ").replace("INDEX ", "INDEX w8_", 1)
               for d in ddl if " ON trip " in d]
    psql("DROP TABLE IF EXISTS w8_trip, w8_src;\n"
         f"CREATE TABLE w8_src AS SELECT {COLS} FROM trip WHERE {NEW} ORDER BY trip_id;\n"
         "CREATE TABLE w8_trip (LIKE trip INCLUDING GENERATED);\n"
         f"INSERT INTO w8_trip ({COLS}) SELECT {COLS} FROM trip WHERE {OLD} ORDER BY trip_id;\n"
         "CREATE UNIQUE INDEX w8_pk ON w8_trip (trip_id);\n"
         + "".join(i + ";\n" for i in indexes) + "SELECT pg_prewarm('w8_src');\nCHECKPOINT;\n")
    return timed_wal(f"INSERT INTO w8_trip ({COLS}) SELECT {COLS} FROM w8_src")


def main():
    banner("W8 check - 500,000 trips appended in time order")
    out = []
    try:
        for design, ddl in (("bare", []), ("everything", EVERYTHING), ("final", final_indexes())):
            runs = [append(ddl) for _ in range(RUNS)]
            secs, wal = (median(r[i] for r in runs) for i in (0, 1))
            out.append([design, round(secs, 2), round(wal, 1)])
            log(f"  {design:<10} {secs:6.2f} s   WAL {wal:7.1f} MB")
    finally:
        psql("DROP TABLE IF EXISTS w8_trip, w8_src;")
    write_csv("w8_append_check", ["design", "seconds", "wal_mb"], out)


if __name__ == "__main__":
    main()
