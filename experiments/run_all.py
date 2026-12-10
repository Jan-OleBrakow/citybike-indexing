import importlib
import sys
import time

import common

EXPERIMENTS = {
    1: "e1_btree_height",
    2: "e2_selectivity",
    3: "e3_clustering",
    4: "e4_composite",
    5: "e5_covering",
    6: "e6_hash_vs_btree",
    7: "e7_write_cost",
    8: "e8_spatial_temporal",
    9: "e9_final_design",
}


def main():
    wanted = [int(a) for a in sys.argv[1:]] or list(EXPERIMENTS)
    common.log(common.scalar("SELECT version()"))
    n_r, b_r = common.table_stats("trip")
    common.log(f"trip: {n_r:,} rows in {b_r:,} blocks of 8 kB")
    t0 = time.time()
    finished = None
    try:
        for n in wanted:
            t = time.time()
            importlib.import_module(EXPERIMENTS[n]).main()
            finished = n
            common.log(f"  [experiment {n} finished in {time.time() - t:.0f} s]")
    finally:
        # put the final indexes back, also after an error
        if finished != 9:
            common.bare()
            common.psql((common.ROOT / "sql" / "03_final_indexes.sql").read_text(encoding="utf-8"))
            common.log("  [final index design restored]")
    common.log(f"\nAll done in {(time.time() - t0) / 60:.1f} minutes.")


if __name__ == "__main__":
    main()
