#!/usr/bin/env bash
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# profile_sweep.sh -- reproduce reports/profile-sweep.md from a clean tree.
#
#   {U1, U2, U4} x {Func, Raw}, five phases measured with mcycle, T_exec measured
#   on the RTL from a VCD, four software baselines.
#
# Prerequisite: the environment is loaded (lab: source ~/RIGOLETTO/env.sh;
# other machines: source scripts/env-ubuntu.sh). Holds the build: only one
# agent/user may run this at a time (see CLAUDE.md / PLAN.md).
#
# Per configuration it does, in this order, with no shortcuts:
#   mage-detach -> mage-gen -> Flist.mage path fix -> mage-attach -> verify
#   rm -rf work-ver -> untraced runs: nttb{U}u (legacy), nttp{U}u, nttp{U}u_raw
#   rm -rf work-ver -> traced runs (TRACE_FAST=1) of the same nttp binaries,
#                      VCD streamed through a FIFO into parse_vcd.py (T_exec)
#   rm -rf work-ver
# and at the end re-attaches the configuration that was attached at the start.
#
# Every `make magesim` is run with MAGE_CHECK_STRICT=1 and its first three lines
# are checked for the configuration-match line; any [WARNING] aborts the sweep.
#
# Environment knobs:
#   UNITS="1 2 4"         configurations to run
#   SKIP_TRACE=1          skip the traced T_exec runs
#   OUT=<dir>             output directory (default reports/profile-sweep-data[-O2])
#   PLOT_PYTHON=<python>  interpreter with matplotlib for the figure
#                         (default python3; the figure is skipped if missing)
#   MAGESIM_ISS_TIMEOUT=<s>  per-run timeout passed to make magesim (default 3600)
#   OPT=-O2               build every program (test, mage.c, syscalls.c) with
#                         whole-file -O2, via make magesim MAGESIM_OPT. Default
#                         empty = the -O0 build all earlier numbers come from.
#                         With OPT=-O2 the defaults become
#                         OUT=reports/profile-sweep-data-O2 and the figure
#                         reports/results-O2.png. Every ELF's DWARF producer
#                         string is checked for the requested level.

set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HERE="$REPO/scripts/profile_sweep"
UNITS="${UNITS:-1 2 4}"
SKIP_TRACE="${SKIP_TRACE:-0}"
OPT="${OPT:-}"
case "$OPT" in
  "")   OTAG=O0; OSUF="" ;;
  -O2)  OTAG=O2; OSUF="-O2" ;;
  *)    echo "[profile_sweep] FATAL: OPT must be empty or -O2 (got '$OPT')" >&2; exit 1 ;;
esac
# Always set, so a stray MAGESIM_OPT in the caller's environment cannot leak in.
export MAGESIM_OPT="$OPT"
OUT="${OUT:-$REPO/reports/profile-sweep-data$OSUF}"
FIG="$REPO/reports/results$OSUF.png"
PLOT_PYTHON="${PLOT_PYTHON:-python3}"
# cva6.py's default of 500 s (Verilator build + simulation) is too short for a
# traced U4 run. On timeout ariane_tb still prints "*** SUCCESS ***", so the
# exit status of make is what is checked below, not that line alone.
export MAGESIM_ISS_TIMEOUT="${MAGESIM_ISS_TIMEOUT:-3600}"
SIM="$REPO/verif/sim"
TESTS="$REPO/verif/tests/custom/mage_tests"

die() { echo "[profile_sweep] FATAL: $*" >&2; exit 1; }
log() { echo "[profile_sweep] $*"; }

# ---- environment ------------------------------------------------------------
: "${CVA6_REPO_DIR:?environment not loaded (CVA6_REPO_DIR unset)}"
: "${MAGE_DIR:?environment not loaded (MAGE_DIR unset)}"
: "${RISCV:?environment not loaded (RISCV unset)}"
: "${RISCV_CC:?environment not loaded (RISCV_CC unset)}"
[ "${DV_SIMULATORS:-}" = "veri-testharness" ] || die "DV_SIMULATORS must be veri-testharness"
[ "$(cd "$CVA6_REPO_DIR" && pwd)" = "$REPO" ] || die "CVA6_REPO_DIR=$CVA6_REPO_DIR is not this checkout ($REPO)"
[ "$(cd "$MAGE_DIR" && pwd)" = "$REPO/ips/Mage-and-Rogue" ] || die "MAGE_DIR does not point into this checkout"

mkdir -p "$OUT"
START_CFG="$(cat "$REPO/.mage_attached_cfg" 2>/dev/null || true)"

# ---- provenance ---------------------------------------------------------------
{
  echo "date: $(date -Iseconds)"
  echo "host: $(uname -n) $(uname -r)"
  echo "repo HEAD: $(git -C "$REPO" rev-parse HEAD)"
  echo "gitlink ips/Mage-and-Rogue: $(git -C "$REPO" ls-tree HEAD ips/Mage-and-Rogue | awk '{print $3}')"
  echo "checked-out ips/Mage-and-Rogue: $(git -C "$MAGE_DIR" rev-parse HEAD)"
  echo "RISCV_CC: $RISCV_CC"
  echo "gcc: $("$RISCV_CC" --version | head -1)"
  echo "verilator: $(verilator --version 2>/dev/null || echo '?')"
  echo "attached at start: ${START_CFG:-none}"
  echo "MAGESIM_OPT: '${MAGESIM_OPT}' ($OTAG)"
} > "$OUT/provenance.txt"
cat "$OUT/provenance.txt"

# ---- generate the benchmark sources -------------------------------------------
python3 "$TESTS/make_bench.py" > "$OUT/make_bench.out"

# ---- helpers ------------------------------------------------------------------
regen() {   # $1 = config file name, e.g. cfg_ntt_2u_3stream.hjson
  local cfg="$1"
  log "regenerating Mage for $cfg"
  (cd "$REPO" && python3 mage-detach)
  make -C "$MAGE_DIR" mage-gen MAGE_CFG_HJSON="config/dae/$cfg"
  # Flist.mage is committed with absolute paths from the author's home.
  sed -i "s|/home/[^/]*/.*/Mage-and-Rogue|$MAGE_DIR|g" "$MAGE_DIR/Flist.mage"
  (cd "$REPO" && python3 mage-attach)
  local st
  st="$(cd "$REPO" && python3 mage-attach --status)"
  echo "$st"
  echo "$st" | grep -q "Config: $cfg " || die "mage-attach --status does not report $cfg"
  echo "$st" | grep -q "Mage SW/RTL Config: $cfg (MATCH)" || die "SW/RTL config not MATCH for $cfg"
  rm -rf "$REPO/work-ver"
}

check_opt() {  # $1 = ELF: every C compilation unit must carry the requested -O level
  local elf="$1" prods bad
  prods="$("$RISCV/bin/${CV_SW_PREFIX:-riscv-none-elf-}readelf" --debug-dump=info "$elf" \
           | grep 'DW_AT_producer' | grep 'GNU C')" || die "no DWARF producer in $elf"
  if [ "$OTAG" = O0 ]; then
    bad="$(echo "$prods" | grep -E ' -O[1-3sgz]?( |$)' || true)"
  else
    bad="$(echo "$prods" | grep -v -- " -$OTAG" || true)"
  fi
  [ -z "$bad" ] || die "$elf: compilation unit(s) not built at $OTAG: $bad"
  echo "    opt check: $(echo "$prods" | wc -l) C units at $OTAG"
}

find_log() {  # $1 = test name, $2 = stamp file; prints the newest log written after the stamp
  local f
  f="$(find "$SIM" -maxdepth 3 -path "*/out_*/veri-testharness_sim/$1.cv32a60x.log" \
         -newer "$2" -print 2>/dev/null | head -1)"
  [ -n "$f" ] || die "simulation log for $1 not found"
  echo "$f"
}

run_magesim() {  # $1 = test name, $2 = expected cfg, $3 = output tag; extra env via caller
  local t="$1" cfg="$2" tag="$3"
  local stamp="$OUT/.stamp.$tag"
  touch "$stamp"
  sleep 1
  log "make magesim TAR=$t/$t.c ${TRACE_FAST:+(TRACE_FAST=1)}"
  set +e
  (cd "$SIM" && MAGE_CHECK_STRICT=1 make magesim TAR="$t/$t.c") > "$OUT/$tag.magesim.out" 2>&1
  local rc=$?
  set -e
  # First three lines: the configuration check. Fail hard on anything else.
  local head3
  head3="$(head -3 "$OUT/$tag.magesim.out")"
  echo "$head3" | sed 's/^/    | /'
  if echo "$head3" | grep -q "WARNING"; then die "configuration warning for $t (see $OUT/$tag.magesim.out)"; fi
  echo "$head3" | grep -q "^\[INFO\] Mage configuration match: $cfg\$" \
    || die "no configuration-match line for $cfg in the first three lines of make magesim ($t)"
  grep -q "WARNING" "$OUT/$tag.magesim.out" && die "WARNING in make magesim output for $t"
  [ $rc -eq 0 ] || die "make magesim failed for $t (rc=$rc)"
  local lg
  lg="$(find_log "$t" "$stamp")"
  grep -q '\*\*\* SUCCESS \*\*\* (tohost = 0)' "$lg.iss" || die "$t did not finish with tohost = 0 ($lg.iss)"
  cp "$lg" "$OUT/$tag.log"
  cp "$(dirname "$(dirname "$lg")")/directed_tests/$t.o" "$OUT/$tag.elf"
  check_opt "$OUT/$tag.elf"
  grep -o 'SUCCESS.*' "$lg.iss" | sed 's/^/    /'
  rm -f "$stamp"
}

# ---- sweep --------------------------------------------------------------------
for U in $UNITS; do
  CFG="cfg_ntt_${U}u_3stream.hjson"
  regen "$CFG"

  # Untraced: performance numbers.
  unset TRACE_FAST
  run_magesim "nttb${U}u"     "$CFG" "u${U}_nttb"
  python3 "$HERE/parse_log.py" --kind nttb --log "$OUT/u${U}_nttb.log" --elf "$OUT/u${U}_nttb.elf" --json "$OUT/u${U}_nttb.json"
  run_magesim "nttp${U}u"     "$CFG" "u${U}_func_nttp"
  python3 "$HERE/parse_log.py" --kind nttp --src "$TESTS/nttp${U}u/nttp${U}u.c" --log "$OUT/u${U}_func_nttp.log" --elf "$OUT/u${U}_func_nttp.elf" --json "$OUT/u${U}_func_nttp.json"
  run_magesim "nttp${U}u_raw" "$CFG" "u${U}_raw_nttp"
  python3 "$HERE/parse_log.py" --kind nttp --src "$TESTS/nttp${U}u_raw/nttp${U}u_raw.c" --log "$OUT/u${U}_raw_nttp.log" --elf "$OUT/u${U}_raw_nttp.elf" --json "$OUT/u${U}_raw_nttp.json"

  if [ "$SKIP_TRACE" != "1" ]; then
    # Traced build is a different model: start from an empty work-ver.
    rm -rf "$REPO/work-ver"
    export TRACE_FAST=1
    for V in func raw; do
      if [ "$V" = raw ]; then T="nttp${U}u_raw"; else T="nttp${U}u"; fi
      TAG="u${U}_${V}"
      # Same binary as the untraced run. Stream the VCD through a named pipe:
      # the multi-GB dump never hits the disk.
      rm -f "$SIM/verilator.vcd"
      mkfifo "$SIM/verilator.vcd"
      python3 "$HERE/parse_vcd.py" "$SIM/verilator.vcd" --json "$OUT/${TAG}_vcd.json" > "$OUT/${TAG}_vcd.out" 2>&1 &
      VCD_PID=$!
      run_magesim "$T" "$CFG" "${TAG}_traced"
      wait "$VCD_PID" || die "VCD parse failed for $T (see $OUT/${TAG}_vcd.out)"
      rm -f "$SIM/verilator.vcd"
      python3 "$HERE/parse_log.py" --kind nttp --src "$TESTS/$T/$T.c" --log "$OUT/${TAG}_traced.log" --elf "$OUT/${TAG}_traced.elf" --json "$OUT/${TAG}_traced.json"
      OD="$RISCV/bin/${CV_SW_PREFIX:-riscv-none-elf-}objdump"
      diff -q <("$OD" -d "$OUT/${TAG}_traced.elf" | tail -n +3) <("$OD" -d "$OUT/${TAG}_nttp.elf" | tail -n +3) >/dev/null \
        || die "traced and untraced binaries differ for $T"
    done
    unset TRACE_FAST
    rm -rf "$REPO/work-ver"
  fi
done

# ---- leave the tree as it was found -------------------------------------------
if [ -n "$START_CFG" ]; then
  regen "$(basename "$START_CFG")"
fi

# ---- tables and figure ---------------------------------------------------------
python3 "$HERE/aggregate.py" "$OUT" --md "$OUT/tables.md" --opt "$OTAG"
if "$PLOT_PYTHON" -c "import matplotlib" 2>/dev/null; then
  "$PLOT_PYTHON" "$HERE/plot.py" "$OUT/summary.json" "$FIG"
else
  log "matplotlib not available for $PLOT_PYTHON: figure skipped (set PLOT_PYTHON)"
fi
# Raw logs and ELFs are large and reproducible; keep only the parsed data.
rm -f "$OUT"/*.log "$OUT"/*.elf
log "done: $OUT/tables.md"
