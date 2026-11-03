#!/usr/bin/env bash
# Standalone lint + simulation of keccak_spm_bridge / obi_spm_arb.
# Touches nothing shared: the Keccak core is exported with `git archive` from the
# keccak repository (the checkout is not modified) into a private build directory.
#
# Usage: run_tb.sh [BUILD_DIR]
#   KECCAK_REPO  path of the edge-group-polito/keccak clone (default ~/home/RIGOLETTO/keccak)
#   KECCAK_REF   ref holding src/rtl (default refs/remotes/origin/loosely-standalone)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD="${1:-$(mktemp -d)}"
KECCAK_REPO="${KECCAK_REPO:-$HOME/home/RIGOLETTO/keccak}"
KECCAK_REF="${KECCAK_REF:-refs/remotes/origin/loosely-standalone}"

mkdir -p "$BUILD/core"
git -C "$KECCAK_REPO" archive "$KECCAK_REF" src/rtl | tar -x -C "$BUILD/core"
echo "[INFO] keccak core: $(git -C "$KECCAK_REPO" rev-parse --short "$KECCAK_REF") ($KECCAK_REF)"
CORE="$BUILD/core/src/rtl"
CORE_SRCS="$CORE/pkg_keccak.sv $CORE/keccak_round_constants_gen.sv $CORE/keccak_round.sv \
           $CORE/keccak_dp.sv $CORE/keccak_cu.sv $CORE/keccak_f.sv"

python3 "$HERE/tb/gen_vectors.py" "$BUILD/tb_vectors.svh"

echo "[INFO] lint: new RTL only (-Wall)"
verilator --lint-only -Wall "$HERE/lint.vlt" \
  $CORE_SRCS "$HERE/rtl/obi_spm_arb.sv" "$HERE/rtl/keccak_spm_bridge.sv" \
  --top-module keccak_spm_bridge 2>&1 | tee "$BUILD/lint.log" || true
verilator --lint-only -Wall "$HERE/rtl/obi_spm_arb.sv" --top-module obi_spm_arb 2>&1 \
  | tee -a "$BUILD/lint.log" || true

echo "[INFO] simulation"
verilator --binary --timing -j 0 -Wno-fatal -Wno-lint -Wno-style \
  -I"$BUILD" --top-module tb_keccak_spm_bridge -Mdir "$BUILD/obj" \
  $CORE_SRCS "$HERE/rtl/obi_spm_arb.sv" "$HERE/rtl/keccak_spm_bridge.sv" \
  "$HERE/tb/tb_keccak_spm_bridge.sv" > "$BUILD/build.log" 2>&1 \
  || { tail -40 "$BUILD/build.log"; exit 1; }
timeout 600 "$BUILD/obj/Vtb_keccak_spm_bridge" | tee "$BUILD/sim.log"
grep -q "RESULT: PASS" "$BUILD/sim.log"
