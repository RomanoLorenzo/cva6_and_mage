#!/usr/bin/env python3
import argparse
import json
import os
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import ConnectionPatch, Patch, Rectangle
import numpy as np

# Set MPLCONFIGDIR to /tmp to avoid permission errors in read-only home dirs
os.environ["MPLCONFIGDIR"] = "/tmp/matplotlib_perf"


def parse_dram_writes(logfile_path):
    """Parses all memory write lines (`mem 0xADDR 0xVAL`) from a simulation log."""
    if not logfile_path.exists():
        print(f"[WARNING] Log file not found: {logfile_path}")
        return None

    dram_writes = {}
    pattern = re.compile(r"mem\s+0x([0-9a-fA-F]+)\s+0x([0-9a-fA-F]+)")
    with open(logfile_path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            m = pattern.search(line)
            if m:
                addr = int(m.group(1), 16)
                val = int(m.group(2), 16)
                dram_writes[addr] = val
    return dram_writes


def load_graph_data(config, root_dir, logdir_override=None):
    """Loads and aggregates cycles and retired instructions for every block in `graph`."""
    params = config.get("params", {})
    graph_cfg = config.get("graph", {})

    dram_base_str = params.get("DRAMBASE", "0x80000000")
    dram_base = int(dram_base_str, 16) if isinstance(dram_base_str, str) else int(dram_base_str)

    results = {}
    block_order = []

    for key, block in graph_cfg.items():
        if not isinstance(block, dict):
            continue

        logfile_rel = block.get("logfile", "")
        if logdir_override is not None:
            srcfile = block.get("srcfile", "")
            src_stem = Path(srcfile).stem if srcfile else key
            opt_lvl = int(block.get("optimization", 0))
            logfile_path = (logdir_override / f"{src_stem}_opt{opt_lvl}.cv32a60x.log").resolve()
            if not logfile_path.exists():
                fallback_path = (logdir_override / f"{src_stem}.cv32a60x.log").resolve()
                if fallback_path.exists():
                    logfile_path = fallback_path
        else:
            logfile_path = (root_dir / logfile_rel).resolve()

        dram_writes = parse_dram_writes(logfile_path)
        if dram_writes is None:
            continue

        stacks_out = []
        total_cycles = 0
        total_instr = 0

        for stack in block.get("stacks", []):
            cyc_offsets = stack.get("cycles_data", [])
            ret_spec = stack.get("retinstr_data", "auto")

            if isinstance(ret_spec, str) and ret_spec.strip().lower() == "auto":
                ret_offsets = [off + 1 for off in cyc_offsets]
            elif isinstance(ret_spec, list):
                ret_offsets = ret_spec
            else:
                raise ValueError(
                    f"Invalid 'retinstr_data' in block '{key}': {ret_spec!r}. "
                    "Expected 'auto' or a list of integer word offsets."
                )

            cyc_val = sum(dram_writes.get(dram_base + off * 4, 0) for off in cyc_offsets)
            ins_val = sum(dram_writes.get(dram_base + off * 4, 0) for off in ret_offsets)

            stacks_out.append({
                "meaning": stack.get("meaning", ""),
                "cycles": cyc_val,
                "instr": ins_val,
                "color": stack.get("color", "#7F8C8D"),
            })
            total_cycles += cyc_val
            total_instr += ins_val

        results[key] = {
            "key": key,
            "srcfile": block.get("srcfile", ""),
            "optimization": block.get("optimization", 0),
            "logfile": logfile_rel,
            "label": block.get("label", key),
            "zoom": bool(block.get("zoom", False)),
            "speedup_with_respect_to": block.get("speedup_with_respect_to", []),
            "stacks": stacks_out,
            "total_cycles": total_cycles,
            "total_instr": total_instr,
        }
        block_order.append(key)
        print(
            f"Loaded {key} ({logfile_path.name}): "
            f"Total Cycles = {total_cycles:,}, Total Instr = {total_instr:,}"
        )

    return block_order, results


def resolve_limit(val, auto_value):
    """Converts a numeric or 'auto' axis limit from JSON to float."""
    if val is None or (isinstance(val, str) and val.strip().lower() == "auto"):
        return auto_value
    return float(val)


def format_speedup_badge(key, res, results, is_zoom_plot, ann_cfg):
    """Builds the speedup badge text and color for a block."""
    refs = [r for r in res["speedup_with_respect_to"] if r in results]
    if not refs:
        return None, None

    # Self-reference baseline
    if len(refs) == 1 and refs[0] == key:
        return "Baseline\n1.00x", ann_cfg.get("baseline_badge_color", "#7F8C8D")

    lines = []
    for ref_key in refs:
        ref_res = results[ref_key]
        sp_cyc = (ref_res["total_cycles"] / res["total_cycles"]) if res["total_cycles"] > 0 else 0.0
        sp_ins = (ref_res["total_instr"] / res["total_instr"]) if res["total_instr"] > 0 else 0.0
        if len(refs) == 1:
            if is_zoom_plot:
                lines.append(f"Spd: {sp_cyc:.2f}x | Red: {sp_ins:.2f}x")
                lines.append(f"(vs {ref_key})")
            else:
                lines.append(f"{sp_cyc:.2f}x cyc | {sp_ins:.2f}x ins")
                lines.append(f"(vs {ref_key})")
        else:
            if is_zoom_plot:
                lines.append(f"Spd: {sp_cyc:.2f}x | Red: {sp_ins:.2f}x (vs {ref_key})")
            else:
                lines.append(f"{sp_cyc:.2f}x cyc (vs {ref_key})")

    return "\n".join(lines), ann_cfg.get("speedup_badge_color", "#2980B9")


def draw_bars(ax, key_list, results, params, is_zoom_plot=False):
    """Draws paired stacked bars (Cycles & Retired Instructions) on an axis."""
    axes_cfg = params.get("axes", {})
    bars_cfg = params.get("bars", {})
    ann_cfg = params.get("annotations", {})

    group_width = float(bars_cfg.get("group_width", 2.4))
    bar_width = float(bars_cfg.get("bar_width", 0.85))
    bar_spacing = float(bars_cfg.get("bar_spacing", 0.12))
    bar_edgecolor = bars_cfg.get("bar_edgecolor", "white")
    bar_linewidth = float(bars_cfg.get("bar_linewidth", 0.7))
    cyc_alpha = float(bars_cfg.get("cycles_bar_alpha", 1.0))
    ins_alpha = float(bars_cfg.get("retinstr_bar_alpha", 0.85))

    max_data_h = max(
        max(results[k]["total_cycles"], results[k]["total_instr"]) for k in key_list
    )
    if max_data_h <= 0:
        max_data_h = 1.0

    # Determine y_min and y_max
    if is_zoom_plot:
        y_min = resolve_limit(axes_cfg.get("y_zoom_min", "0"), 0.0)
        y_max = resolve_limit(axes_cfg.get("y_zoom_max", "auto"), max_data_h * 1.32)
        thresh_cyc = float(ann_cfg.get("segment_label_min_cycles_zoom", 900))
        thresh_ins = float(ann_cfg.get("segment_label_min_instr_zoom", 800))
    else:
        y_min = resolve_limit(axes_cfg.get("y_min", "0"), 0.0)
        y_max = resolve_limit(axes_cfg.get("y_max", "auto"), max_data_h * 1.26)
        thresh_cyc = float(ann_cfg.get("segment_label_min_cycles", 2500))
        thresh_ins = float(ann_cfg.get("segment_label_min_instr", 2000))

    seg_fontsize = float(ann_cfg.get("segment_label_fontsize", 7.5))
    tot_offset = float(ann_cfg.get("total_label_offset_ratio", 0.01)) * y_max
    tot_fontsize = float(ann_cfg.get("total_label_fontsize", 8.0))
    badge_offset = float(ann_cfg.get("speedup_badge_offset_ratio", 0.09)) * y_max
    badge_fontsize = float(ann_cfg.get("speedup_badge_fontsize", 8.0))

    x_centers = np.arange(len(key_list)) * group_width
    max_bar_plus_badge = 0.0

    for idx, key in enumerate(key_list):
        res = results[key]
        xc = x_centers[idx]
        x_cyc = xc - (bar_width / 2.0 + bar_spacing / 2.0)
        x_ins = xc + (bar_width / 2.0 + bar_spacing / 2.0)

        # Plot Cycles Bar
        bottom_cyc = 0
        for st in res["stacks"]:
            val = st["cycles"]
            if val > 0:
                ax.bar(
                    x_cyc, val, bar_width, bottom=bottom_cyc,
                    color=st["color"], edgecolor=bar_edgecolor,
                    linewidth=bar_linewidth, alpha=cyc_alpha,
                )
                if val >= thresh_cyc:
                    ax.text(
                        x_cyc, bottom_cyc + val / 2.0, f"{val:,}",
                        ha="center", va="center", color="white",
                        fontsize=seg_fontsize, fontweight="bold",
                        bbox=dict(
                            boxstyle="round,pad=0.15", facecolor="black",
                            alpha=0.35, lw=0,
                        ),
                    )
                bottom_cyc += val

        ax.text(
            x_cyc, bottom_cyc + tot_offset, f"{res['total_cycles']:,}\n(Cycles)",
            ha="center", va="bottom", fontsize=tot_fontsize,
            fontweight="bold", color="#1A252F",
        )

        # Plot Retired Instructions Bar
        bottom_ins = 0
        for st in res["stacks"]:
            val = st["instr"]
            if val > 0:
                ax.bar(
                    x_ins, val, bar_width, bottom=bottom_ins,
                    color=st["color"], edgecolor=bar_edgecolor,
                    linewidth=bar_linewidth, alpha=ins_alpha,
                )
                if val >= thresh_ins:
                    ax.text(
                        x_ins, bottom_ins + val / 2.0, f"{val:,}",
                        ha="center", va="center", color="white",
                        fontsize=seg_fontsize, fontweight="bold",
                        bbox=dict(
                            boxstyle="round,pad=0.15", facecolor="black",
                            alpha=0.35, lw=0,
                        ),
                    )
                bottom_ins += val

        ax.text(
            x_ins, bottom_ins + tot_offset, f"{res['total_instr']:,}\n(Instr)",
            ha="center", va="bottom", fontsize=tot_fontsize,
            fontweight="bold", color="#2C3E50",
        )

        # Speedup Badge
        max_h = max(bottom_cyc, bottom_ins)
        badge_text, badge_col = format_speedup_badge(key, res, results, is_zoom_plot, ann_cfg)
        if badge_text:
            ax.text(
                xc, max_h + badge_offset, badge_text,
                ha="center", va="bottom", fontsize=badge_fontsize,
                fontweight="bold", color=badge_col,
                bbox=dict(
                    boxstyle="round,pad=0.35", facecolor="white",
                    edgecolor=badge_col, lw=1.5, alpha=0.95,
                ),
            )
            max_bar_plus_badge = max(max_bar_plus_badge, max_h + badge_offset)
        else:
            max_bar_plus_badge = max(max_bar_plus_badge, max_h + tot_offset)

    ax.set_xticks(x_centers)
    ax.set_xticklabels(
        [results[k]["label"] for k in key_list],
        fontsize=float(axes_cfg.get("x_tick_fontsize", 10.0)),
        fontweight="bold",
    )
    ax.set_ylabel(
        axes_cfg.get("y_label", "Count (Decimal Units)"),
        fontsize=float(axes_cfg.get("y_label_fontsize", 11)),
        fontweight="bold",
        labelpad=10,
    )
    ax.set_ylim(y_min, y_max)
    ax.grid(
        axis="y",
        linestyle=axes_cfg.get("grid_linestyle", "--"),
        alpha=float(axes_cfg.get("grid_alpha", 0.4)),
    )

    return x_centers, group_width, max_bar_plus_badge


def plot_chart(block_order, results, config, root_dir):
    """Generates and saves the stacked column chart (with optional zoom subplot)."""
    params = config.get("params", {})
    fig_cfg = params.get("figure", {})
    axes_cfg = params.get("axes", {})
    zoom_box_cfg = params.get("zoom_box", {})
    legend_map = params.get("legend", {})
    legend_style = params.get("legend_style", {})

    plt.rcParams["font.sans-serif"] = fig_cfg.get("font_family", "DejaVu Sans")
    plt.rcParams["axes.edgecolor"] = axes_cfg.get("axes_edgecolor", "#CCCCCC")
    plt.rcParams["axes.linewidth"] = float(axes_cfg.get("axes_linewidth", 0.8))

    zoom_keys = [k for k in block_order if results[k]["zoom"]]
    has_zoom = len(zoom_keys) > 0

    dpi = int(fig_cfg.get("dpi", 300))

    if has_zoom:
        figsize = tuple(fig_cfg.get("figsize", [19, 15]))
        height_ratios = fig_cfg.get("subplot_height_ratios", [1, 1.15])
        hspace = float(fig_cfg.get("subplot_hspace", 0.25))
        fig, (ax_top, ax_bot) = plt.subplots(
            2, 1, figsize=figsize, dpi=dpi,
            gridspec_kw={"height_ratios": height_ratios, "hspace": hspace},
        )
    else:
        figsize = tuple(fig_cfg.get("figsize_no_zoom", [19, 10]))
        fig, ax_top = plt.subplots(1, 1, figsize=figsize, dpi=dpi)
        ax_bot = None

    # 1. Top subplot (all blocks)
    x_top, gw, _ = draw_bars(ax_top, block_order, results, params, is_zoom_plot=False)
    ax_top.set_title(
        params.get("graph_title", "Performance Profiling"),
        fontsize=float(axes_cfg.get("title_fontsize", 14)),
        fontweight="bold",
        pad=20,
    )

    if legend_map:
        handles = [
            Patch(facecolor=color, edgecolor="white", label=name)
            for name, color in legend_map.items()
        ]
        ax_top.legend(
            handles=handles,
            loc=legend_style.get("loc", "upper right"),
            fontsize=float(legend_style.get("fontsize", 9.5)),
            framealpha=float(legend_style.get("framealpha", 0.95)),
        )

    # 2. Bottom zoomed subplot (if enabled)
    if has_zoom and ax_bot is not None:
        draw_bars(ax_bot, zoom_keys, results, params, is_zoom_plot=True)
        ax_bot.set_title(
            params.get("zoom_title", "Zoomed View"),
            fontsize=float(axes_cfg.get("zoom_title_fontsize", 12)),
            fontweight="bold",
            pad=12,
            color="#1A252F",
        )

        # Zoom box bounding the zoomed blocks on ax_top
        zoom_indices = [block_order.index(k) for k in zoom_keys]
        min_idx, max_idx = min(zoom_indices), max(zoom_indices)
        zoom_x_start = x_top[min_idx] - gw * 0.52
        zoom_x_end = x_top[max_idx] + gw * 0.52

        max_zoom_h = max(
            max(results[k]["total_cycles"], results[k]["total_instr"]) for k in zoom_keys
        )
        top_ylim = ax_top.get_ylim()[1]
        auto_zoom_box_ymax = max(max_zoom_h * 1.45, top_ylim * 0.36)
        zoom_y_max = resolve_limit(zoom_box_cfg.get("y_max", "auto"), auto_zoom_box_ymax)

        zb_edge = zoom_box_cfg.get("edgecolor", "#5D6D7E")
        zb_face = zoom_box_cfg.get("facecolor", "#EBF5FB")
        zb_alpha = float(zoom_box_cfg.get("alpha", 0.25))
        zb_ls = zoom_box_cfg.get("linestyle", "--")
        zb_lw = float(zoom_box_cfg.get("linewidth", 1.5))

        rect_fill = Rectangle(
            (zoom_x_start, 0), zoom_x_end - zoom_x_start, zoom_y_max,
            linewidth=zb_lw, edgecolor=zb_edge, facecolor=zb_face,
            alpha=zb_alpha, linestyle=zb_ls, zorder=0,
        )
        ax_top.add_patch(rect_fill)

        rect_border = Rectangle(
            (zoom_x_start, 0), zoom_x_end - zoom_x_start, zoom_y_max,
            linewidth=zb_lw, edgecolor=zb_edge, facecolor="none",
            linestyle=zb_ls, zorder=5,
        )
        ax_top.add_patch(rect_border)

        con_left = ConnectionPatch(
            xyA=(zoom_x_start, 0), coordsA=ax_top.transData,
            xyB=(0, 1), coordsB=ax_bot.transAxes,
            color=zb_edge, linestyle=zb_ls, linewidth=max(zb_lw - 0.2, 0.8),
        )
        con_right = ConnectionPatch(
            xyA=(zoom_x_end, 0), coordsA=ax_top.transData,
            xyB=(1, 1), coordsB=ax_bot.transAxes,
            color=zb_edge, linestyle=zb_ls, linewidth=max(zb_lw - 0.2, 0.8),
        )
        fig.add_artist(con_left)
        fig.add_artist(con_right)

        for spine in ax_bot.spines.values():
            spine.set_edgecolor(zb_edge)
            spine.set_linewidth(max(zb_lw - 0.2, 0.8))

    dest_path = params.get("dest_path", "scripts/")
    filename = params.get("filename", "NTT_results.png")
    out_img = (root_dir / dest_path / filename).resolve()
    out_img.parent.mkdir(parents=True, exist_ok=True)

    plt.savefig(out_img, dpi=dpi, bbox_inches="tight")
    plt.close()
    print(f"\n[SUCCESS] Generated chart: {out_img}")


def print_summary_table(block_order, results):
    """Prints a decimal summary table of totals and speedups."""
    print("\n" + "=" * 90)
    print("PERFORMANCE SUMMARY (DECIMAL COUNTS)")
    print("=" * 90)
    print(f"{'Block':<18} {'Label':<30} {'Cycles':>12} {'Instr':>12} {'Speedup (Cyc / Ins)'}")
    print("-" * 90)

    for key in block_order:
        res = results[key]
        refs = [r for r in res["speedup_with_respect_to"] if r in results]
        sp_parts = []
        for ref_key in refs:
            ref_res = results[ref_key]
            sc = (ref_res["total_cycles"] / res["total_cycles"]) if res["total_cycles"] > 0 else 0.0
            si = (ref_res["total_instr"] / res["total_instr"]) if res["total_instr"] > 0 else 0.0
            sp_parts.append(f"{sc:.2f}x / {si:.2f}x vs {ref_key}")
        sp_str = ", ".join(sp_parts) if sp_parts else "-"
        print(f"{key:<18} {res['label']:<30} {res['total_cycles']:>12,d} {res['total_instr']:>12,d} {sp_str}")
    print("=" * 90)


def main():
    root_dir = Path(__file__).resolve().parent.parent
    default_cfg = Path(__file__).resolve().parent / "plot_perf.json"

    parser = argparse.ArgumentParser(
        description="Generic stacked column performance plotter driven by JSON configuration."
    )
    parser.add_argument(
        "config",
        nargs="?",
        default=str(default_cfg),
        help="Path to the JSON configuration file (default: scripts/plot_perf.json).",
    )
    parser.add_argument(
        "--logdir",
        type=str,
        default=None,
        help="Optional directory overriding the 'logfile' paths in JSON (used by make magesim-all).",
    )
    args = parser.parse_args()

    cfg_path = Path(args.config)
    if not cfg_path.is_absolute():
        cfg_path = (Path.cwd() / cfg_path).resolve()

    if not cfg_path.exists():
        print(f"[ERROR] Configuration file not found: {cfg_path}")
        return 1

    logdir_override = None
    if args.logdir is not None:
        logdir_override = Path(args.logdir)
        if not logdir_override.is_absolute():
            logdir_override = (root_dir / logdir_override).resolve()
        print(f"[INFO] Bypassing JSON 'logfile' paths; reading logs from: {logdir_override}")

    with open(cfg_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    block_order, results = load_graph_data(config, root_dir, logdir_override=logdir_override)
    if not results:
        print("[ERROR] No simulation log files could be loaded. Nothing to plot.")
        return 1

    print_summary_table(block_order, results)
    plot_chart(block_order, results, config, root_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
