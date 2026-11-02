# RIGOLETTO — Mage + CVA6 working rules

Read this before running anything. These are server-specific and none of them are in
the upstream README.

## Environment

```bash
source ~/RIGOLETTO/env.sh      # NOT cva6_and_mage/setup-env.sh
```

`setup-env.sh` hardcodes `CVA6_REPO_DIR` to the original author's home; `env.sh`
sources it and then overrides. It also activates `~/RIGOLETTO/tools/venv`.

**Never set `SPIKE_SRC_DIR`.** `cva6.py` compares `spike -v` against that directory's
git hash. The default (vendored `riscv-isa-sim`, `60e57248`) is what
`/software/spike/spike` was built from; overriding it aborts the run.

## Regenerating Mage from a config

```bash
cd $CVA6_DIR
python3 mage-detach                                    # MUST come first
cd ips/Mage-and-Rogue
make mage-gen MAGE_CFG_HJSON=config/dae/<cfg>.hjson
cd $CVA6_DIR
# Flist.mage is committed with absolute paths from the author's home - rewrite them:
sed -i "s|/home/[^/]*/.*/Mage-and-Rogue|$MAGE_DIR|g" ips/Mage-and-Rogue/Flist.mage
python3 mage-attach                                    # no -c: attaches what sw/mage.h records
rm -rf work-ver                                        # REQUIRED after any config change
```

- `mage-attach` **will not re-patch an already-attached SoC**. Without `mage-detach`
  first, the SoC keeps the old address map and `mage-attach --status` reports `DESYNC`
  against the freshly generated RTL.
- Regenerating `Flist.mage` properly would need `bender`, which is not installed. The
  `sed` is the workaround.
- Delete `work-ver` again when switching between traced (`TRACE_FAST=1`) and untraced
  builds — they are different models.

## Running a test

```bash
cd $CVA6_DIR/verif/sim
make magesim TAR=ntt4u/ntt4u.c
```

**`make magesim` only *warns* on a configuration mismatch** (`check_mage_cfg.py` runs
without `--strict`) and proceeds anyway, producing wrong results. **Always read its
first three lines** before trusting any number.

## Cost of a rebuild

A full `rm -rf work-ver` Verilator rebuild measured **35-75 s** with a warm build cache
(26.10.2026), not the ~15 min of a cold build. A three-config sweep (U1/U2/U4) is a few
minutes, not an afternoon. Do not avoid rebuilds out of caution.

## Shared-state warning for parallel work

`make mage-gen` rewrites generated RTL **in the working tree**, `mage-attach` patches
the SoC, and there is a single `work-ver`. **Only one agent may hold the build at a
time.** See `PLAN.md` for the serialisation protocol.

## Submodule

The gitlink often lags. Check before blaming the code:

```bash
git ls-tree HEAD ips/Mage-and-Rogue
git -C ips/Mage-and-Rogue rev-parse HEAD
```

`ips/Mage-and-Rogue` is the one that matters. The standalone `~/RIGOLETTO/Mage-and-Rogue`
clone is redundant.

## Reporting performance numbers

Three intervals, which differ by up to 70x at U4. **Always say which one.**

| interval | what it covers |
|---|---|
| `T_exec` | FSM in EXEC only — flatters the design badly, the only one that improves with U |
| `T_kernel` | + reconfiguration + START/poll |
| `T_total` | + scatter/gather — the only one a caller experiences |

**Default to `T_total`.** Also note the software baseline is weak: the reference
`montgomery_reduce()` takes an `int64_t` that `rv32imc` emulates. Measure a 32-bit-only
or rv64 baseline before quoting any speedup outside the project.
