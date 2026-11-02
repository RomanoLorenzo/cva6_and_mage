#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: plot.py
# Description: Regenerate results.png from summary.json with every segment
#              labelled with its own cycle count, so nothing has to be read off
#              by subtraction.
#
# Usage: plot.py summary.json results.png

import json
import pathlib
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from aggregate import SW_LABELS  # noqa: E402

SEGMENTS = [  # key, label, colour
    ("scatter",    "1. initial SpM write (scatter)",         "#4c72b0"),
    ("cfg_static", "2. stage-independent configuration",     "#dd8452"),
    ("cfg_stage",  "3. stage-dependent configuration (x8)",  "#c44e52"),
    ("T_exec",     "4a. hardware execution, T_exec (FSM EXEC)", "#55a868"),
    ("overhead",   "4b. START write + DONE polling",         "#a1d99b"),
    ("gather",     "5. final SpM read (gather)",             "#8172b3"),
]


def main():
    s = json.load(open(sys.argv[1]))
    C = s["configs"]
    opt = s.get("opt", "O0")
    build = "GCC -O0 (default magesim build)" if opt == "O0" else f"whole-file GCC -{opt}"
    order = [f"U{u}_{v}" for u in (1, 2, 4) for v in ("func", "raw") if f"U{u}_{v}" in C]
    names = [f"U{C[k]['U']} {'Func' if C[k]['variant'] == 'func' else 'Raw'}" for k in order]

    fig, (ax, bx) = plt.subplots(2, 1, figsize=(15, 11),
                                 gridspec_kw={"height_ratios": [3.2, 1.6]})
    y = list(range(len(order)))[::-1]
    for yi, k in zip(y, order):
        c = C[k]
        left = 0
        for key, lab, col in SEGMENTS:
            w = c[key]
            ax.barh(yi, w, left=left, color=col, edgecolor="white", height=0.62,
                    label=lab if yi == y[0] else None)
            # Every segment gets its number: inside if it fits, else above/below.
            if w >= 1500:
                ax.text(left + w / 2, yi, f"{w:,}", ha="center", va="center",
                        fontsize=8.5, color="white", fontweight="bold")
            else:
                dy = 0.40 if key in ("cfg_static", "overhead") else -0.40
                ax.annotate(f"{w:,}", xy=(left + w / 2, yi + (0.31 if dy > 0 else -0.31)),
                            xytext=(left + w / 2, yi + dy), ha="center",
                            va="bottom" if dy > 0 else "top", fontsize=7.5, color=col,
                            fontweight="bold",
                            arrowprops=dict(arrowstyle="-", color=col, lw=0.6))
            left += w
        ax.text(left + 250, yi, f"T_total {c['T_total']:,}\n(T_kernel {c['T_kernel']:,}, "
                f"T_exec {c['T_exec']:,})", va="center", fontsize=8.5)
    ax.set_yticks(y)
    ax.set_yticklabels(names, fontsize=10)
    ax.set_xlabel("cycles (CVA6 mcycle; T_exec from the VCD)")
    xmax = max(C[k]["T_total"] for k in order)
    ax.set_xlim(0, xmax * 1.25)
    ax.set_title("ML-DSA forward NTT (n = 256) on Mage + CVA6: T_total by phase, "
                 "every segment measured (labels are the segment's own cycles)\n"
                 f"software built with {build}", fontsize=11)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.09), ncol=3, fontsize=8.5,
              frameon=False)
    ax.grid(axis="x", alpha=0.3)

    # Software baselines against T_total, log scale, every bar labelled.
    k0 = order[0]
    lab = SW_LABELS[opt]
    base = [(f"{lab[k][0]}. {lab[k][3]}", C[k0][k])
            for k in ("sw_ref", "sw32_o0", "swref_o2", "sw32_o2")]
    bars = base + [(f"{n} T_total", C[k]["T_total"]) for n, k in zip(names, order)]
    cols = ["#7f7f7f"] * len(base) + ["#4c72b0"] * len(order)
    xs = range(len(bars))
    bx.bar(xs, [b[1] for b in bars], color=cols)
    for xi, (lab, v) in zip(xs, bars):
        bx.text(xi, v * 1.08, f"{v:,}", ha="center", va="bottom", fontsize=8)
    bx.set_yscale("log")
    bx.set_ylim(1e4, max(b[1] for b in bars) * 3)
    bx.set_xticks(list(xs))
    bx.set_xticklabels([b[0] for b in bars], rotation=20, ha="right", fontsize=8.5)
    bx.set_ylabel("cycles (log)")
    bx.set_title(f"Software baselines (measured in the {names[0]} binary) vs accelerator T_total",
                 fontsize=10)
    bx.grid(axis="y", alpha=0.3)

    fig.tight_layout()
    fig.savefig(sys.argv[2], dpi=130)


if __name__ == "__main__":
    main()
