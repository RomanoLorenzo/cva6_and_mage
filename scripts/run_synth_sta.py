#!/usr/bin/env python3
"""
Automate ASIC logic synthesis (Yosys + slang) and Static Timing Analysis (OpenSTA)
for CVA6, Mage, or individual RTL modules/submodules.
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path


SRAM_MODULES = [
    "sram_wrapper",
    "fpga_sram_wrapper",
    "SyncDpRam",
    "AsyncDpRam",
    "AsyncThreePortRam",
    "SyncThreePortRam",
    "SyncDpRam_ind_r_w",
]


def expand_vars(text: str, env: dict) -> str:
    def repl(match):
        var = match.group(1) or match.group(2)
        return env.get(var, match.group(0))

    return re.sub(r"\$\{([^}]+)\}|\$([A-Za-z_][A-Za-z0-9_]*)", repl, text)


def parse_flist(flist_path: Path, env: dict, visited=None):
    if visited is None:
        visited = set()
    resolved = flist_path.resolve()
    if resolved in visited:
        return [], [], []
    visited.add(resolved)

    defines = []
    incdirs = []
    files = []

    with open(resolved, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("//") or line.startswith("#"):
                continue
            line = expand_vars(line, env)
            if line.startswith("+define+"):
                defines.append(line[len("+define+") :])
            elif line.startswith("+incdir+"):
                incdirs.append(line[len("+incdir+") :])
            elif line.startswith("-F ") or line.startswith("-f "):
                sub_path = Path(line[3:].strip())
                if not sub_path.is_absolute():
                    sub_path = resolved.parent / sub_path
                d, i, fl = parse_flist(sub_path, env, visited)
                defines.extend(d)
                incdirs.extend(i)
                files.extend(fl)
            else:
                p = Path(line)
                if not p.is_absolute():
                    p = resolved.parent / p
                files.append(str(p))

    return defines, incdirs, files


def dedup_preserve(seq):
    seen = set()
    out = []
    for item in seq:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def main():
    parser = argparse.ArgumentParser(description="Run Yosys+slang synthesis and OpenSTA timing analysis.")
    parser.add_argument("--scope", choices=["mage", "cva6", "soc", "custom"], default="mage")
    parser.add_argument("--top", default="")
    parser.add_argument("--flist", action="append", default=[])
    parser.add_argument("--clk-port", default="clk_i")
    parser.add_argument("--clk-period", type=float, default=1.0, help="Clock period in ns (default: 1.0)")
    parser.add_argument("--lib", default="", help="Path to Liberty (.lib) file")
    parser.add_argument("--hier", type=int, default=0, help="1 to keep hierarchy, 0 to flatten (default: 0)")
    parser.add_argument("--blackbox-sram", type=int, default=1, help="1 to blackbox SRAM primitives (default: 1)")
    parser.add_argument(
        "--synth-opt",
        choices=["min", "speed", "area", "aggressive"],
        default="min",
        help="Synthesis optimization level (default: min)",
    )
    parser.add_argument("--mode", choices=["all", "synth", "sta"], default="all")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--target", default=os.environ.get("TARGET_CFG", "cv32a60x"))
    args = parser.parse_args()

    repo_dir = Path(os.environ.get("CVA6_REPO_DIR", Path(__file__).resolve().parent.parent)).resolve()
    env = dict(os.environ)
    env["CVA6_REPO_DIR"] = str(repo_dir)
    env["TARGET_CFG"] = args.target
    env.setdefault("HPDCACHE_DIR", str(repo_dir / "core/cache_subsystem/hpdcache"))
    env.setdefault("HPDCACHE_TARGET_CFG", str(repo_dir / "core/include/cva6_hpdcache_default_config_pkg.sv"))

    lib_path = Path(
        args.lib
        or env.get(
            "PDK_NANGATE45_LIB",
            str(repo_dir / "tools/OpenROAD-flow-scripts/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib"),
        )
    )
    if not lib_path.is_file():
        print(f"[ERROR] Liberty file not found: {lib_path}", file=sys.stderr)
        sys.exit(1)

    if args.scope == "mage":
        top = args.top or "mage_axi_wrapper"
        flists = [repo_dir / "ips/Mage-and-Rogue/Flist.mage"]
    elif args.scope == "cva6":
        top = args.top or "cva6"
        flists = [repo_dir / "core/Flist.cva6"]
    elif args.scope == "soc":
        top = args.top or "ariane_testharness"
        flists = [
            repo_dir / "core/Flist.cva6",
            repo_dir / "ips/Mage-and-Rogue/Flist.mage",
        ]
    else:
        if not args.flist:
            print("[ERROR] --scope custom requires at least one --flist", file=sys.stderr)
            sys.exit(1)
        top = args.top or "top"
        flists = [Path(f) for f in args.flist]

    if args.flist and args.scope != "custom":
        flists = [Path(f) for f in args.flist]

    out_dir = Path(args.out_dir or (repo_dir / "verif/sim/out_synth" / f"{args.scope}_{top}")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    defines, incdirs, files = [], [], []
    for fl in flists:
        d, i, f = parse_flist(fl, env)
        defines.extend(d)
        incdirs.extend(i)
        files.extend(f)

    if args.scope == "mage":
        tc_clk = repo_dir / "vendor/pulp-platform/tech_cells_generic/src/rtl/tc_clk.sv"
        if tc_clk.is_file():
            files.insert(0, str(tc_clk))
    elif args.scope == "soc":
        extra_soc_files = [
            repo_dir / "corev_apu/tb/ariane_soc_pkg.sv",
            repo_dir / "corev_apu/tb/ariane_axi_pkg.sv",
            repo_dir / "corev_apu/tb/ariane_peripherals.sv",
            repo_dir / "corev_apu/tb/ariane_testharness.sv",
        ]
        files.extend(str(p) for p in extra_soc_files if p.is_file())

    defines = dedup_preserve(defines)
    incdirs = dedup_preserve(incdirs)
    files = dedup_preserve(files)

    netlist_v = out_dir / f"{top}_netlist.v"
    synth_ys = out_dir / "synth.ys"
    synth_log = out_dir / "yosys.log"
    sdc_file = out_dir / "constraints.sdc"
    sta_tcl = out_dir / "run_sta.tcl"
    sta_log = out_dir / "sta.log"

    if args.mode in ("all", "synth"):
        slang_args = ["--top", top, "--ignore-assertions"]
        if args.hier:
            slang_args.append("--best-effort-hierarchy")
        if args.blackbox_sram:
            for m in SRAM_MODULES:
                slang_args.extend(["--blackboxed-module", m])
        for d in defines:
            slang_args.extend(["-D", d])
        for inc in incdirs:
            slang_args.extend(["-I", inc])
        slang_args.extend(files)

        abc_delay_ps = int(round(args.clk_period * 1000.0))
        keep_hier_flag = "" if args.hier else " -flatten"

        if args.synth_opt == "min":
            pre_opt = "opt -fast"
            synth_flags = f"-top {top}{keep_hier_flag} -noshare"
            post_opt = ""
            abc_cmd = f"abc -liberty {lib_path}"
            clean_cmd = "opt_clean"
        elif args.synth_opt == "speed":
            pre_opt = "opt"
            synth_flags = f"-top {top}{keep_hier_flag}"
            post_opt = ""
            abc_cmd = f"abc -D {abc_delay_ps} -liberty {lib_path}"
            clean_cmd = "opt_clean -purge"
        elif args.synth_opt == "area":
            pre_opt = "opt -full"
            synth_flags = f"-top {top}{keep_hier_flag} -relativeshare"
            post_opt = "share -aggressive\nopt -full"
            abc_cmd = f"abc -liberty {lib_path}"
            clean_cmd = "opt_clean -purge"
        else:  # aggressive
            pre_opt = "opt -full"
            synth_flags = f"-top {top}{keep_hier_flag} -booth -arith_tree -relativeshare"
            post_opt = "share -aggressive\nopt -full"
            abc_cmd = f"abc -D {abc_delay_ps} -liberty {lib_path}"
            clean_cmd = "opt_clean -purge"

        ys_content = f"""plugin -i slang
read_slang {' '.join(slang_args)}
hierarchy -check -top {top}
proc
{pre_opt}
synth {synth_flags}
{post_opt}
dfflibmap -liberty {lib_path}
{abc_cmd}
{clean_cmd}
stat -liberty {lib_path}
write_verilog -noattr -noexpr {netlist_v}
"""
        synth_ys.write_text(ys_content, encoding="utf-8")
        print(
            f"[SYNTH] Running Yosys + slang on top='{top}' "
            f"(scope='{args.scope}', opt='{args.synth_opt}', hier={args.hier}, blackbox_sram={args.blackbox_sram})..."
        )
        with open(synth_log, "w", encoding="utf-8") as lf:
            proc = subprocess.run(["yosys", "-s", str(synth_ys)], stdout=lf, stderr=subprocess.STDOUT, text=True)
        if proc.returncode != 0:
            print(f"[ERROR] Yosys failed (exit {proc.returncode}). Tail of {synth_log}:", file=sys.stderr)
            tail = synth_log.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
            print("\n".join(tail), file=sys.stderr)
            sys.exit(proc.returncode)
        print(f"[SYNTH] Netlist written to: {netlist_v}")

    if args.mode in ("all", "sta"):
        if not netlist_v.is_file():
            print(f"[ERROR] Netlist not found: {netlist_v}. Run synth first.", file=sys.stderr)
            sys.exit(1)

        # OpenSTA's Verilog parser does not support #(.Param(...)) overrides on instances;
        # strip parameter override blocks into a dedicated *_sta.v netlist for STA.
        sta_netlist_v = out_dir / f"{top}_sta.v"
        raw_netlist = netlist_v.read_text(encoding="utf-8", errors="replace")
        cleaned_netlist = re.sub(r"#\(\s*(?:\.[A-Za-z0-9_]+\([^)]*\)\s*,?\s*)+\)\s*", "", raw_netlist)
        if args.blackbox_sram and "module sram_wrapper" not in cleaned_netlist:
            cleaned_netlist = (
                "module sram_wrapper (input clk_i, input rst_ni, input req_i, input we_i, "
                "input [9:0] addr_i, input [31:0] wdata_i, input [3:0] be_i, "
                "input pwrgate_ni, output pwrgate_ack_no, input set_retentive_ni, output [31:0] rdata_o);\nendmodule\n\n"
                + cleaned_netlist
            )
        sta_netlist_v.write_text(cleaned_netlist, encoding="utf-8")

        sdc_content = f"create_clock -name {args.clk_port} -period {args.clk_period} [get_ports {args.clk_port}]\n"
        sdc_file.write_text(sdc_content, encoding="utf-8")

        tcl_content = f"""read_liberty {lib_path}
read_verilog {sta_netlist_v}
link_design {top}
read_sdc {sdc_file}
report_checks -path_delay max -fields {{slew cap input_pins nets fanout}}
report_wns
report_tns
exit
"""
        sta_tcl.write_text(tcl_content, encoding="utf-8")
        print(f"[STA] Running OpenSTA on '{top}' (CLK_PORT={args.clk_port}, CLK_PERIOD={args.clk_period} ns)...")
        with open(sta_log, "w", encoding="utf-8") as lf:
            proc = subprocess.run(
                ["sta", "-no_init", "-exit", str(sta_tcl)],
                stdout=lf,
                stderr=subprocess.STDOUT,
                text=True,
            )
        if proc.returncode != 0:
            print(f"[ERROR] OpenSTA failed (exit {proc.returncode}). Tail of {sta_log}:", file=sys.stderr)
            tail = sta_log.read_text(encoding="utf-8", errors="replace").splitlines()[-40:]
            print("\n".join(tail), file=sys.stderr)
            sys.exit(proc.returncode)

    # Print concise summary
    print("\n" + "=" * 64)
    print(f" Area & Fmax Summary | Top: {top} | Scope: {args.scope}")
    print("=" * 64)

    if synth_log.is_file():
        y_text = synth_log.read_text(encoding="utf-8", errors="replace")
        area_matches = re.findall(rf"Chip area for (?:top )?module '\\{re.escape(top)}':\s*([0-9.]+)", y_text)
        cell_matches = re.findall(r"Number of cells:\s*(\d+)", y_text)
        if area_matches:
            area_um2 = float(area_matches[-1])
            print(f"  Chip Area       : {area_um2:.2f} um^2")
            if "NangateOpenCellLibrary" in lib_path.name:
                ge = area_um2 / 0.798
                print(f"  Gate Equiv (GE) : {ge:.0f} GE (Nangate45 NAND2_X1 = 0.798 um^2)")
        else:
            print("  Chip Area       : (see yosys.log)")
        if args.hier:
            sub_areas = re.findall(r"Chip area for (?:top )?module '\\([^']+)':\s*([0-9.]+)", y_text)
            if len(sub_areas) > 1:
                print("  Submodule Areas (local, top 15 by area):")
                seen_mods = {}
                for mod, val in sub_areas:
                    seen_mods[mod] = float(val)
                for mod, val in sorted(seen_mods.items(), key=lambda x: x[1], reverse=True)[:15]:
                    print(f"    - {mod:<45s} : {val:10.2f} um^2")
        if cell_matches:
            print(f"  Total Cells     : {cell_matches[-1]}")
        print(f"  Yosys Log       : {synth_log}")

    if sta_log.is_file():
        s_text = sta_log.read_text(encoding="utf-8", errors="replace")
        wns_match = re.search(r"wns\s+(?:max\s+)?(-?[0-9.]+)", s_text)
        slack_matches = re.findall(r"(-?[0-9.]+)\s+slack\s+\((?:MET|VIOLATED)\)", s_text)
        if wns_match:
            wns = float(wns_match.group(1))
        elif slack_matches:
            wns = min(float(x) for x in slack_matches)
        else:
            wns = None

        if wns is not None:
            min_period = args.clk_period - wns
            fmax_mhz = (1000.0 / min_period) if min_period > 0 else float("inf")
            print(f"  Target Period   : {args.clk_period:.3f} ns ({1000.0 / args.clk_period:.1f} MHz)")
            print(f"  Worst Slack(WNS): {wns:.3f} ns")
            print(f"  Min Period      : {min_period:.3f} ns")
            print(f"  Estimated Fmax  : {fmax_mhz:.2f} MHz")
        else:
            print("  Estimated Fmax  : (no constrained register-to-register path found; see sta.log)")
        print(f"  OpenSTA Log     : {sta_log}")

    print("=" * 64)


if __name__ == "__main__":
    main()
