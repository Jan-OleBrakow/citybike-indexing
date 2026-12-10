import math

from common import (ONLY_BITMAPSCAN, ONLY_INDEXSCAN, ONLY_SEQSCAN, banner, bare, explain, index_info,
                    log, prewarm, psql, rows, save_plan, table_stats, timed, write_csv)

FRACTIONS = [0.00001, 0.0001, 0.001, 0.003, 0.01, 0.03, 0.1, 0.2, 0.3, 0.5, 0.8]
RUNS = 3


def main():
    bare()
    banner("Experiment 2 - selectivity: index scan vs. bitmap scan vs. linear scan")
    psql("DROP INDEX IF EXISTS e2_distance;")
    build = timed("CREATE INDEX e2_distance ON trip (distance_m)")
    psql("ANALYZE trip;")
    prewarm("trip", "e2_distance")
    info = index_info("e2_distance")
    n_r, b_r = table_stats("trip")
    h = info["levels_above_leaf"] + 1
    log(f"  trip: n_r={n_r:,} b_r={b_r:,}; index on distance_m: {info['mb']} MB, "
        f"{h} levels, {info['leaf_pages']:,} leaf pages, built in {build:.1f} s")

    arr = ", ".join(str(f) for f in FRACTIONS)
    cuts = rows(f"SELECT unnest(percentile_disc(ARRAY[{arr}]) WITHIN GROUP (ORDER BY distance_m)) FROM trip")
    out = []
    for frac, (cut,) in zip(FRACTIONS, cuts):
        q = f"SELECT count(*), sum(price_cents) FROM trip WHERE distance_m < {cut}"
        chosen = explain(q, runs=RUNS)
        chosen_ssd = explain(q, "SET random_page_cost = 1.1;\n", runs=RUNS)
        seq = explain(q, ONLY_SEQSCAN, runs=RUNS)
        idx = explain(q, ONLY_INDEXSCAN, runs=RUNS)
        bmp = explain(q, ONLY_BITMAPSCAN, runs=RUNS)
        n = int(rows(f"SELECT count(*) FROM trip WHERE distance_m < {cut}")[0][0])
        leaf_part = math.ceil(info["leaf_pages"] * n / n_r)
        pred_index = h + leaf_part + n
        # expected number of different blocks hit by n random rows
        pred_distinct = b_r * (1 - (1 - 1 / b_r) ** n)
        pred_bitmap = h + leaf_part + round(pred_distinct)
        out.append([frac, cut, n, b_r, pred_index, pred_bitmap,
                    seq.blocks, round(seq.ms, 2), round(seq.est_cost),
                    idx.blocks, round(idx.ms, 2), round(idx.est_cost),
                    bmp.blocks, round(bmp.ms, 2), round(bmp.est_cost),
                    chosen.access, round(chosen.ms, 2), chosen.scan_est_rows, chosen_ssd.access])
        log(f"  {frac * 100:8.3f}%  n={n:>9,}  seq {seq.ms:8.1f} ms | index {idx.ms:8.1f} ms "
            f"({idx.blocks:>9,} blk, predicted {pred_index:>9,}) | bitmap {bmp.ms:8.1f} ms "
            f"({bmp.blocks:>7,} blk, predicted {pred_bitmap:>7,}) | optimizer: {chosen.access}"
            f" / with random_page_cost=1.1: {chosen_ssd.access}")
        if frac == 0.01:
            save_plan("e2_index_scan_1pct", q, ONLY_INDEXSCAN, "E2: 1 % of the rows through a plain secondary index scan")
            save_plan("e2_bitmap_scan_1pct", q, ONLY_BITMAPSCAN, "E2: the same query as a bitmap index scan + bitmap heap scan")
            save_plan("e2_seq_scan_1pct", q, ONLY_SEQSCAN, "E2: the same query as a linear scan")
    write_csv("e2_selectivity",
              ["fraction", "cutoff_distance_m", "matching_rows", "b_r",
               "predicted_index_blocks", "predicted_bitmap_blocks",
               "seq_blocks", "seq_ms", "seq_est_cost",
               "index_blocks", "index_ms", "index_est_cost",
               "bitmap_blocks", "bitmap_ms", "bitmap_est_cost",
               "optimizer_choice", "optimizer_ms", "optimizer_est_rows",
               "optimizer_choice_rpc_1_1"], out)
    psql("DROP INDEX e2_distance;")


if __name__ == "__main__":
    main()
