from __future__ import annotations

import csv
import io
import json
import os
import re
import statistics
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

CONTAINER = os.environ.get("CITYBIKE_CONTAINER", "citybike-db")
PSQL = ["docker", "exec", "-i", CONTAINER, "psql", "-U", "citybike", "-d", "citybike",
        "-X", "-q", "-t", "--csv", "-v", "ON_ERROR_STOP=1"]
PREAMBLE = "SET max_parallel_workers_per_gather = 0;\nSET jit = off;\n"
RUNS = 5

ROOT = Path(__file__).resolve().parent.parent
RESULTS = Path(os.environ.get("CITYBIKE_RESULTS", ROOT / "results"))
PLANS = RESULTS / "plans"

ONLY_SEQSCAN = "SET enable_indexscan = off; SET enable_indexonlyscan = off; SET enable_bitmapscan = off;\n"
ONLY_INDEXSCAN = "SET enable_seqscan = off; SET enable_bitmapscan = off; SET enable_indexonlyscan = off;\n"
ONLY_BITMAPSCAN = "SET enable_seqscan = off; SET enable_indexscan = off; SET enable_indexonlyscan = off;\n"


def psql(sql: str) -> str:
    proc = subprocess.run(PSQL, input=(PREAMBLE + sql).encode("utf-8"), capture_output=True)
    if proc.returncode != 0:
        raise RuntimeError(f"psql failed:\n{proc.stderr.decode('utf-8', 'replace')}\n--- SQL ---\n{sql[:2000]}")
    return proc.stdout.decode("utf-8")


def rows(sql: str) -> list[list[str]]:
    return [r for r in csv.reader(io.StringIO(psql(sql))) if r]


def scalar(sql: str) -> str:
    return rows(sql)[-1][0]


def timed(sql: str, settings: str = "") -> float:
    out = psql(settings + "\\timing on\n" + sql.rstrip().rstrip(";") + ";\n\\timing off\n")
    times = re.findall(r"Time: ([\d.]+) ms", out)
    if not times:
        raise RuntimeError("no timing in output: " + out[:500])
    return sum(float(t) for t in times) / 1000.0


def timed_wal(sql: str, settings: str = "") -> tuple[float, float]:
    out = psql(settings
               + "SELECT pg_current_wal_insert_lsn() AS lsn0 \\gset\n"
               + "\\timing on\n" + sql.rstrip().rstrip(";") + ";\n\\timing off\n"
               + "SELECT 'WAL=' || pg_wal_lsn_diff(pg_current_wal_insert_lsn(), :'lsn0');\n")
    secs = sum(float(t) for t in re.findall(r"Time: ([\d.]+) ms", out)) / 1000.0
    wal = float(re.search(r"WAL=(\d+)", out).group(1)) / 1048576
    return secs, wal


@dataclass
class Measurement:
    ms: float
    ms_min: float
    blocks: int
    rows: int
    est_cost: float
    est_rows: int
    nodes: list[str] = field(default_factory=list)
    indexes: list[str] = field(default_factory=list)
    heap_fetches: int = 0
    removed_by_filter: int = 0
    index_searches: int = 0
    scan_est_rows: int = -1
    scan_rows: int = -1
    plan: dict = field(default_factory=dict)

    @property
    def access(self) -> str:
        for n in self.nodes:
            if "Scan" in n and n != "Bitmap Index Scan":
                return n
        return self.nodes[0]


def _walk(node: dict, m: Measurement) -> None:
    m.nodes.append(node["Node Type"])
    if m.scan_est_rows < 0 and "Scan" in node["Node Type"] and node["Node Type"] != "Bitmap Index Scan":
        m.scan_est_rows = int(node["Plan Rows"])
        m.scan_rows = int(node["Actual Rows"] * node.get("Actual Loops", 1))
    if "Index Name" in node:
        m.indexes.append(node["Index Name"])
    m.heap_fetches += node.get("Heap Fetches", 0)
    m.index_searches += node.get("Index Searches", 0)
    m.removed_by_filter += node.get("Rows Removed by Filter", 0) * node.get("Actual Loops", 1)
    for child in node.get("Plans", []):
        _walk(child, m)


def explain(query: str, settings: str = "", runs: int = RUNS) -> Measurement:
    q = query.strip().rstrip(";")
    # run once more than needed: the first run only warms the cache
    stmt = f"EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON) {q};\n"
    out = rows(settings + stmt * (runs + 1))
    plans = [json.loads(r[0])[0] for r in out][1:]
    times = [p["Execution Time"] for p in plans]
    root = plans[-1]["Plan"]
    m = Measurement(
        ms=statistics.median(times), ms_min=min(times),
        blocks=root.get("Shared Hit Blocks", 0) + root.get("Shared Read Blocks", 0),
        rows=int(root["Actual Rows"]), est_cost=root["Total Cost"], est_rows=int(root["Plan Rows"]),
        plan=plans[-1],
    )
    _walk(root, m)
    return m


def save_plan(name: str, query: str, settings: str = "", note: str = "") -> None:
    PLANS.mkdir(parents=True, exist_ok=True)
    q = query.strip().rstrip(";")
    text = psql(settings + f"\\o /dev/null\nEXPLAIN (ANALYZE) {q};\n\\o\n"
                + f"EXPLAIN (ANALYZE, BUFFERS, TIMING OFF) {q};\n")
    text = "\n".join(line.strip('"') for line in text.splitlines())
    header = f"-- {note}\n" if note else ""
    extra = f"-- session settings: {' '.join(settings.split())}\n" if settings.strip() else ""
    (PLANS / f"{name}.txt").write_text(f"{header}{extra}{q};\n\n{text}\n", encoding="utf-8")


def write_csv(name: str, header: list[str], data: list[list]) -> Path:
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f"{name}.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(data)
    print(f"  -> {path.relative_to(ROOT) if path.is_relative_to(ROOT) else path}")
    return path


def index_info(index: str) -> dict:
    size = int(scalar(f"SELECT pg_relation_size('{index}')"))
    info = {"bytes": size, "mb": round(size / 1048576, 1)}
    am = scalar(f"SELECT am.amname FROM pg_class c JOIN pg_am am ON am.oid = c.relam WHERE c.relname = '{index}'")
    info["method"] = am
    if am == "btree":
        r = rows(f"SELECT tree_level, internal_pages, leaf_pages, avg_leaf_density FROM pgstatindex('{index}')")[0]
        info.update(levels_above_leaf=int(r[0]), internal_pages=int(r[1]), leaf_pages=int(r[2]),
                    leaf_density=float(r[3]))
    return info


def table_stats(table: str) -> tuple[int, int]:
    r = rows(f"SELECT count(*), pg_relation_size('{table}') / 8192 FROM {table}")[0]
    return int(r[0]), int(r[1])


def bare() -> None:
    psql((ROOT / "sql" / "04_drop_final_indexes.sql").read_text(encoding="utf-8"))


def prewarm(*relations: str) -> None:
    psql("".join(f"SELECT pg_prewarm('{r}');\n" for r in relations))


def log(msg: str) -> None:
    print(msg, flush=True)


def banner(title: str) -> None:
    log("\n" + "=" * 78 + f"\n{title}\n" + "=" * 78)


if __name__ == "__main__":
    print(scalar("SELECT version()"))
    sys.exit(0)
