import math

from common import (ONLY_SEQSCAN, banner, bare, explain, index_info, log, psql, save_plan, scalar,
                    table_stats, write_csv)

SIZES = [1_000, 10_000, 100_000, 1_000_000, 10_000_000]
PROBES = 10_000

# usable bytes per page / 20 bytes per index entry
MAX_FANOUT = (8192 - 24 - 16) // 20


def lookup_batch(table: str, n_rows: int):
    setup = f"""
        CREATE TEMP TABLE probe AS
            SELECT (1 + floor(random() * {n_rows}))::bigint AS k FROM generate_series(1, {PROBES});
        ANALYZE probe;
        SET enable_hashjoin = off; SET enable_mergejoin = off; SET enable_seqscan = off;
        SET enable_bitmapscan = off; SET enable_indexonlyscan = off; SET enable_material = off;
        SET enable_memoize = off;
    """
    return explain(f"SELECT count(t.payload) FROM probe p JOIN {table} t ON t.id = p.k", setup)


def part_a():
    banner("Experiment 1A - height and lookup cost vs. number of rows")
    out = []
    for n in SIZES:
        t = f"scale_{n}"
        psql(f"""
            DROP TABLE IF EXISTS {t};
            CREATE TABLE {t} AS
                SELECT i::bigint AS id, md5(i::text) || md5((i + 1)::text) AS payload
                FROM generate_series(1, {n}) AS i;
            VACUUM (ANALYZE) {t};
        """)
        n_r, b_r = table_stats(t)
        key = n // 2
        q = f"SELECT * FROM {t} WHERE id = {key}"
        seq = explain(q, ONLY_SEQSCAN)
        psql(f"CREATE UNIQUE INDEX {t}_id ON {t} (id); ANALYZE {t};")
        one = explain(q)
        batch = lookup_batch(t, n)
        info = index_info(f"{t}_id")
        levels = info["levels_above_leaf"] + 1
        bound = max(1, math.ceil(math.log(n, math.ceil(MAX_FANOUT / 2))))
        entries_per_leaf = n / info["leaf_pages"]
        if n == SIZES[-1]:
            save_plan("e1_seq_scan_10m", q, ONLY_SEQSCAN, "E1: point query with no usable index")
            save_plan("e1_index_scan_10m", q, "", "E1: the same point query through the B+-tree")
        out.append([n, b_r, round(seq.ms, 3), seq.blocks, info["mb"], levels, bound,
                    info["leaf_pages"], info["internal_pages"], round(entries_per_leaf, 1),
                    info["leaf_density"], one.blocks, round(one.ms, 4),
                    round(batch.blocks / PROBES, 2), round(batch.ms * 1000 / PROBES, 2),
                    one.access])
        log(f"  n={n:>10,}  b_r={b_r:>7,}  seq: {seq.blocks:>7,} blocks {seq.ms:9.2f} ms | "
            f"index: levels={levels} (bound {bound}) {one.blocks} blocks, "
            f"{batch.ms * 1000 / PROBES:.2f} us/lookup over {PROBES} lookups")
    write_csv("e1a_height_vs_rows",
              ["rows", "heap_blocks", "seqscan_ms", "seqscan_blocks", "index_mb", "levels",
               "textbook_height_bound", "leaf_pages", "internal_pages", "entries_per_leaf",
               "leaf_density_pct", "lookup_blocks", "lookup_ms_single", "lookup_blocks_avg",
               "lookup_us_avg", "plan"], out)


def part_b():
    banner("Experiment 1B - fan-out: bigint key vs. ~200-byte string key (10^6 rows)")
    n = 1_000_000
    psql(f"""
        DROP TABLE IF EXISTS fanout;
        CREATE TABLE fanout AS
            SELECT i::bigint AS id,
                   md5(i::text) || md5((i + 1)::text) || md5((i + 2)::text)
                     || md5((i + 3)::text) || md5((i + 4)::text) || md5((i + 5)::text) AS long_key,
                   repeat('x', 160) || md5(i::text) AS shared_prefix_key
            FROM generate_series(1, {n}) AS i;
        CREATE INDEX fanout_id ON fanout (id);
        CREATE INDEX fanout_long ON fanout (long_key);
        CREATE INDEX fanout_prefix ON fanout (shared_prefix_key);
        VACUUM (ANALYZE) fanout;
    """)
    out = []
    for idx, col, label in [("fanout_id", "id", "bigint (8 bytes)"),
                            ("fanout_long", "long_key", "random string (192 bytes)"),
                            ("fanout_prefix", "shared_prefix_key", "string with 160-byte shared prefix (192 bytes)")]:
        info = index_info(idx)
        key = scalar(f"SELECT quote_literal({col}::text) FROM fanout WHERE id = {n // 2}")
        m = explain(f"SELECT * FROM fanout WHERE {col} = {key}")
        leaf_fan = n / info["leaf_pages"]
        inner_fan = (info["leaf_pages"] + info["internal_pages"] - 1) / max(1, info["internal_pages"])
        out.append([label, info["mb"], info["levels_above_leaf"] + 1, info["leaf_pages"],
                    info["internal_pages"], round(leaf_fan, 1), round(inner_fan, 1), m.blocks, m.access])
        log(f"  {label:<48} {info['mb']:>7} MB  levels={info['levels_above_leaf'] + 1}  "
            f"leaf pages={info['leaf_pages']:>6}  inner pages={info['internal_pages']:>5}  "
            f"entries/leaf={leaf_fan:6.1f}  children/inner={inner_fan:6.1f}  lookup={m.blocks} blocks")
    write_csv("e1b_fanout", ["key", "index_mb", "levels", "leaf_pages", "internal_pages",
                             "entries_per_leaf", "children_per_inner_node", "lookup_blocks", "plan"], out)


def cleanup():
    psql("".join(f"DROP TABLE IF EXISTS scale_{n};\n" for n in SIZES) + "DROP TABLE IF EXISTS fanout;")


def main():
    bare()
    part_a()
    part_b()
    cleanup()


if __name__ == "__main__":
    main()
