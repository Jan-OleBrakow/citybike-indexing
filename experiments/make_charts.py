import csv
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "results"
CHARTS = RESULTS / "charts"

BLUE, RED, GREEN, GREY = "#1f5fa8", "#c0392b", "#2e8b57", "#666666"

plt.rcParams.update({
    "font.family": "DejaVu Sans", "font.size": 8.5,
    "axes.grid": True, "grid.color": "#dddddd", "grid.linewidth": 0.6, "axes.axisbelow": True,
    "legend.fontsize": 8, "legend.framealpha": 1, "legend.edgecolor": "#bbbbbb",
    "lines.linewidth": 1.4, "lines.markersize": 5,
})


def load(name: str) -> list[dict]:
    with (RESULTS / f"{name}.csv").open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def human(v, _pos=None) -> str:
    if v >= 1_000_000:
        return f"{v / 1_000_000:g}M"
    if v >= 1_000:
        return f"{v / 1_000:g}K"
    return f"{v:g}"


def save(fig, name: str):
    CHARTS.mkdir(parents=True, exist_ok=True)
    fig.savefig(CHARTS / f"{name}.png", dpi=200, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    print(f"  -> results/charts/{name}.png")


def fig_e1():
    d = load("e1a_height_vs_rows")
    x = [int(r["rows"]) for r in d]
    seq = [int(r["seqscan_blocks"]) for r in d]
    idx = [int(r["lookup_blocks"]) for r in d]
    bound = [int(r["textbook_height_bound"]) + 1 for r in d]
    fig, ax = plt.subplots(figsize=(6.0, 2.7))
    ax.plot(x, seq, color=RED, marker="s", label="Linear scan, measured")
    ax.plot(x, bound, color=GREY, linestyle="--", marker="", label="B+-tree, book's upper bound (height + 1)")
    ax.plot(x, idx, color=BLUE, marker="o", label="B+-tree lookup, measured")
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_ylim(1.5, 600_000)
    ax.xaxis.set_major_formatter(FuncFormatter(human)); ax.yaxis.set_major_formatter(FuncFormatter(human))
    ax.minorticks_off()
    ax.set_xlabel("Rows in the table")
    ax.set_ylabel("Blocks read")
    ax.annotate(f"{seq[-1]:,}", (x[-1], seq[-1]), xytext=(-6, 4), textcoords="offset points", ha="right")
    ax.annotate(f"{idx[-1]}", (x[-1], idx[-1]), xytext=(-6, 5), textcoords="offset points", ha="right")
    ax.legend(loc="upper left")
    save(fig, "fig1_point_query")


def fig_e2():
    d = load("e2_selectivity")
    x = [float(r["fraction"]) * 100 for r in d]
    fig, (a1, a2) = plt.subplots(1, 2, figsize=(6.6, 2.8))

    a1.plot(x, [int(r["predicted_index_blocks"]) for r in d], color=BLUE, linestyle="--", label="Index scan, formula")
    a1.plot(x, [int(r["index_blocks"]) for r in d], color=BLUE, marker="o", linestyle="", label="Index scan, measured")
    a1.plot(x, [int(r["predicted_bitmap_blocks"]) for r in d], color=GREEN, linestyle="--", label="Bitmap scan, formula")
    a1.plot(x, [int(r["bitmap_blocks"]) for r in d], color=GREEN, marker="^", linestyle="", label="Bitmap scan, measured")
    a1.axhline(int(d[0]["b_r"]), color=RED, linewidth=1, label="Linear scan ($b_r$)")
    a1.set_xscale("log"); a1.set_yscale("log"); a1.minorticks_off()
    a1.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}%"))
    a1.yaxis.set_major_formatter(FuncFormatter(human))
    a1.set_xlabel("Rows selected"); a1.set_ylabel("Blocks read")
    a1.set_title("(a) Blocks: formula and measurement", fontsize=8.5)
    a1.legend(loc="upper left", fontsize=6.8)

    a2.plot(x, [float(r["seq_ms"]) for r in d], color=RED, marker="s", label="Linear scan")
    a2.plot(x, [max(float(r["index_ms"]), 0.01) for r in d], color=BLUE, marker="o", label="Index scan")
    a2.plot(x, [max(float(r["bitmap_ms"]), 0.01) for r in d], color=GREEN, marker="^", label="Bitmap scan")
    a2.axvline(0.04, color=GREY, linestyle=":", linewidth=1)
    a2.axvline(8, color=GREY, linestyle=":", linewidth=1)
    a2.text(0.045, 0.02, "disk\n(book)", fontsize=6.5, color=GREY, va="bottom", ha="left")
    a2.text(7, 0.02, "memory\n(measured)", fontsize=6.5, color=GREY, va="bottom", ha="right")
    a2.set_xscale("log"); a2.set_yscale("log"); a2.minorticks_off()
    a2.xaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:g}%"))
    a2.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:,g}"))
    a2.set_xlabel("Rows selected"); a2.set_ylabel("Time (ms, warm cache)")
    a2.set_title("(b) Time and break-even points", fontsize=8.5)
    a2.legend(loc="upper left", fontsize=6.8)
    fig.tight_layout(w_pad=1.5)
    save(fig, "fig2_selectivity")


def fig_e7():
    d = load("e7a_insert_cost")
    k = [int(r["indexes"]) for r in d]
    secs = [float(r["seconds"]) for r in d]
    names = ["none", "trip_id", "rider,\ntime", "station,\ntime", "bike", "distance",
             "position\n(GiST)", "interval\n(GiST)"]
    fig, ax = plt.subplots(figsize=(6.0, 2.5))
    colors = [BLUE] * 6 + [GREEN] * 2
    bars = ax.bar(k, secs, width=0.6, color=colors, edgecolor="black", linewidth=0.5)
    for b, s in zip(bars, secs):
        ax.annotate(f"{s:.1f}", (b.get_x() + b.get_width() / 2, s), xytext=(0, 2),
                    textcoords="offset points", ha="center", fontsize=7.5)
    ax.set_xticks(k)
    ax.set_xticklabels([f"{i}\n{n}" for i, n in zip(k, names)], fontsize=7)
    ax.grid(axis="x", visible=False)
    ax.set_ylim(0, max(secs) * 1.15)
    ax.set_xlabel("Indexes on the table (each bar adds the one named under it)")
    ax.set_ylabel("Seconds")
    save(fig, "fig3_insert_cost")


def fig_e7_fill():
    d = load("e7b_bulk_load")
    measured = [float(d[i]["leaf_fill_pct"]) for i in (0, 1, 2)]
    book = [66.7, 50, 50]
    labels = ["Random order", "Ascending order", "Descending order"]
    fig, ax = plt.subplots(figsize=(6.0, 2.1))
    pos = range(len(labels))
    ax.bar([p - 0.18 for p in pos], book, width=0.36, color="white", edgecolor="black", hatch="///",
           linewidth=0.6, label="Book")
    ax.bar([p + 0.18 for p in pos], measured, width=0.36, color=BLUE, edgecolor="black",
           linewidth=0.6, label="Measured")
    for p, b, m in zip(pos, book, measured):
        ax.annotate(f"{b:.0f} %", (p - 0.18, b), xytext=(0, 2), textcoords="offset points", ha="center", fontsize=7)
        ax.annotate(f"{m:.1f} %", (p + 0.18, m), xytext=(0, 2), textcoords="offset points", ha="center", fontsize=7)
    ax.set_xticks(list(pos)); ax.set_xticklabels(labels)
    ax.set_ylim(0, 105); ax.set_ylabel("Leaf fill")
    ax.grid(axis="x", visible=False)
    ax.legend(loc="upper right", ncol=2)
    save(fig, "fig4_leaf_fill")


def main():
    print("Charts")
    fig_e1()
    fig_e2()
    fig_e7()
    fig_e7_fill()


if __name__ == "__main__":
    main()
