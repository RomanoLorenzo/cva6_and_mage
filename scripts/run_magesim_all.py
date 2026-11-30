#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# Solderpad Hardware License, Version 2.1, see LICENSE.md for details.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: run_magesim_all.py
# Description: Automates Mage RTL/SW generation, SoC attachment, Verilation,
#              compilation/simulation of all tests in plot_perf.json, and plotting.

import argparse
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(root_dir))

from util.check_mage_cfg import extract_expected_config
from util.mage_soc_manager import MageSoCManager


def run_cmd(cmd, cwd, env=None, desc=None):
    if desc:
        print(f"\n[MAGESIM-ALL] {desc}")
    print(f"[CMD] {' '.join(str(c) for c in cmd)}")
    subprocess.run(cmd, cwd=str(cwd), env=env, check=True)


def ensure_mage_hardware(expected_cfg_str, root_path):
    """Ensures Mage RTL/SW, SoC attachment, and Verilator model match expected_cfg_str."""
    verilated_bin = root_path / "work-ver" / "Variane_testharness"

    if expected_cfg_str is None:
        if not verilated_bin.exists():
            run_cmd(
                ["make", "verilate", "verilator=verilator --no-timing", "target=cv32a60x", "defines="],
                cwd=root_path,
                desc="Verilator binary missing; building CVA6 SoC model...",
            )
        else:
            print("[INFO] Pure CPU SW test (no MAGE_CFG_HJSON tag). Using existing Verilator binary.")
        return

    expected_cfg_path = (root_path / expected_cfg_str).resolve()
    if not expected_cfg_path.exists():
        raise FileNotFoundError(f"Expected Mage config HJSON not found: {expected_cfg_path}")

    manager = MageSoCManager(root_dir=root_path)
    is_attached = manager.is_attached()
    attached_cfg = manager.get_attached_config_path()
    gen_cfg = manager.get_generated_config_path()

    already_ready = (
        is_attached
        and attached_cfg is not None
        and gen_cfg is not None
        and attached_cfg.name == expected_cfg_path.name
        and gen_cfg.name == expected_cfg_path.name
        and verilated_bin.exists()
    )

    if already_ready:
        print(
            f"[INFO] Hardware already generated, attached, and verilated for "
            f"{expected_cfg_path.name}. Skipping rebuild."
        )
        return

    mage_ip_dir = root_path / "ips" / "Mage-and-Rogue"
    cfg_rel_to_mage = expected_cfg_path.relative_to(mage_ip_dir)

    # 1. Generate Mage RTL and SW headers (including sw/mage.h tag)
    run_cmd(
        ["make", "-C", str(mage_ip_dir), "mage-gen", f"MAGE_CFG_HJSON={cfg_rel_to_mage}"],
        cwd=root_path,
        desc=f"Generating Mage RTL & SW for {expected_cfg_path.name}...",
    )

    # 2. Attach Mage to CVA6 SoC
    run_cmd(
        ["python3", str(root_path / "mage-attach"), "-c", str(expected_cfg_path.relative_to(root_path))],
        cwd=root_path,
        desc=f"Attaching Mage ({expected_cfg_path.name}) to CVA6 SoC...",
    )

    # 3. Re-verilate CVA6 + Mage SoC
    # run_cmd(
    #     ["make", "verilate", "verilator=verilator --no-timing", "target=cv32a60x", "defines="],
    #     cwd=root_path,
    #     desc=f"Verilating CVA6 + Mage SoC ({expected_cfg_path.name})...",
    # )


def main():
    default_cfg = root_dir / "scripts" / "plot_perf.json"
    today_str = datetime.date.today().strftime("%Y-%m-%d")
    default_sim_out = root_dir / "verif" / "sim" / f"out_{today_str}" / "veri-testharness_sim"

    parser = argparse.ArgumentParser(
        description="Run all simulations defined in plot_perf.json and generate performance plot."
    )
    parser.add_argument("--config", type=str, default=str(default_cfg), help="Path to plot_perf.json")
    parser.add_argument("--sim-out-dir", type=str, default=str(default_sim_out), help="Simulation log directory")
    args = parser.parse_args()

    cfg_path = Path(args.config).resolve()
    sim_out_dir = Path(args.sim_out_dir).resolve()

    if not cfg_path.exists():
        print(f"[ERROR] JSON configuration not found: {cfg_path}", file=sys.stderr)
        return 1

    with open(cfg_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    graph_cfg = config.get("graph", {})
    mage_tests_dir = root_dir / "verif" / "tests" / "custom" / "mage_tests"

    completed_runs = set()

    for key, block in graph_cfg.items():
        if not isinstance(block, dict):
            continue

        srcfile_rel = block.get("srcfile")
        if not srcfile_rel:
            print(f"[ERROR] Block '{key}' is missing 'srcfile' in {cfg_path}", file=sys.stderr)
            return 1

        srcfile_path = (root_dir / srcfile_rel).resolve()
        if not srcfile_path.exists():
            print(f"[ERROR] Source file not found for '{key}': {srcfile_path}", file=sys.stderr)
            return 1

        opt_lvl = int(block.get("optimization", 0))
        tar_rel = srcfile_path.relative_to(mage_tests_dir)

        run_id = (str(tar_rel), opt_lvl)
        if run_id in completed_runs:
            print(f"\n[INFO] Block '{key}': ({tar_rel}, OPT={opt_lvl}) already simulated in this batch. Skipping.")
            continue

        print("\n" + "=" * 80)
        print(f"[MAGESIM-ALL] Processing block '{key}': TAR={tar_rel}, OPT={opt_lvl}")
        print("=" * 80)

        expected_cfg_str = extract_expected_config(srcfile_path)
        ensure_mage_hardware(expected_cfg_str, root_dir)

        sim_env = os.environ.copy()
        sim_env["MAGE_CHECK_STRICT"] = "1" if expected_cfg_str is not None else "0"

        run_cmd(
            ["make", "-C", str(root_dir / "verif" / "sim"), "magesim", f"TAR={tar_rel}", f"OPT={opt_lvl}"],
            cwd=root_dir,
            env=sim_env,
            desc=f"Compiling & simulating {tar_rel} (OPT={opt_lvl})...",
        )
        completed_runs.add(run_id)

    print("\n" + "=" * 80)
    print("[MAGESIM-ALL] All simulations complete. Generating performance plot...")
    print("=" * 80)

    run_cmd(
        ["python3", str(root_dir / "scripts" / "plot_perf.py"), str(cfg_path), "--logdir", str(sim_out_dir)],
        cwd=root_dir,
        desc="Plotting performance results using fresh simulation logs...",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
