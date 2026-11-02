# RIGOLETTO — plan: chained NTT pipeline and SHAKE in the accelerator

Branch: `keccak_study`. Written 2026-10-28.
Background: [`KECCAK_ON_MAGE_STUDY.md`](KECCAK_ON_MAGE_STUDY.md). Build rules: [`CLAUDE.md`](CLAUDE.md).

## The goal, and what actually stands in the way

Run **NTT → pointwise → accumulate → INTT** on one polynomial without the coefficients
ever leaving the scratchpad, and get SHAKE output into the scratchpad without a CPU
round-trip.

Where the cycles are today (U1 Raw, `T_total` = 23,005):

| phase | cycles | share |
|---|---:|---:|
| initial SpM write | 8,873 | 38.6% |
| final SpM read | 9,541 | 41.5% |
| configuration (both kinds) | ~1,926 | 8.4% |
| actual execution | 2,665 | 11.6% |

**80% of the time is data movement in and out of the scratchpad**, and it is identical
in all seven measured configurations. At ~34 cycles per word it is MMIO store latency,
not bandwidth. Remove it and U1 Raw goes to ~4,600 cycles — from 7.89x to about 39x.

The second structural problem: **4 computing units are slower than 1** (27,084 vs
23,005 cycles, Raw). Stage-dependent reconfiguration grows with U while computation
shrinks. Even removing both scatter/gather and stage-dependent configuration leaves
U4 behind U1, because stage-*independent* configuration at U4 is ~3,454 cycles against
~1,489 of actual compute. Any mechanism that fixes reconfiguration must cover the
initial configuration too, or multi-CU never pays off.

And the decision that shapes the Keccak half of this: **Keccak does not go in the PE
array.** The PE has no bitwise operations at all; even with them added it would need
~600 cycles per permutation against the dedicated core's 24; and rejection sampling is
not expressible on an affine-addressing CGRA at any effort. Study §1 has the full
argument. The core stays where it is and we build the plumbing.

## Agents

Six, in [`.claude/agents/`](.claude/agents/). Each one has its own brief with the
specific file:line evidence it needs; none of them should be launched without reading
`CLAUDE.md`.

| agent | what it settles | holds build lock |
|---|---|---|
| `mage-kernel-len` | does Mage's dormant `kernel_len > 1` mode remove stage-dependent reconfiguration | yes |
| `mage-profile-sweep` | authoritative cycle breakdown from the RTL instead of from a plot | yes |
| `mage-bank-conflict` | is concurrent external access to the SpM safe, and under what contract | yes |
| `mage-chain-pipeline` | the actual chained pipeline — this is where the speedup is | yes |
| `keccak-spm-bridge` | Keccak core as a second master on the SpM external port | design no, build yes |
| `mage-pe-logic-ops` | bitwise opcodes in the PE — gated, probably should not run | yes |

## Critical constraint: the build is a single shared resource

`make mage-gen` rewrites generated RTL **in the working tree**, `python3 mage-attach`
patches the SoC, and there is one `work-ver`. Two agents regenerating Mage with
different configurations at the same time corrupt each other, and
`make magesim` only *warns* on a configuration mismatch before running anyway and
producing wrong numbers.

**Only one agent may hold the build at a time.** This is not a style preference; the
failure is silent wrong results, which is the worst kind.

Two ways to get parallelism anyway:

- **Design-phase parallelism.** `keccak-spm-bridge` can do all its reading, core
  characterisation and RTL authoring without touching the build. Launch it alongside
  the serial lane and let it queue for the build at the end.
- **Worktrees.** `isolation: "worktree"` gives an agent its own checkout and therefore
  its own `work-ver`. Costs disk (CVA6 is large) and needs the submodule to come
  along — verify that before relying on it.

## Order

### Phase 0 — ground truth (serial, ~half a day)

Run `mage-profile-sweep` and `mage-bank-conflict`. In either order; both only need the
existing configurations.

These exist because the current numbers come from a plot whose segment labels had to
be reconstructed by subtraction, and because the concurrency that Phase 2 depends on
is documented only by a comment in the RTL that the mux does not appear to enforce.
Both are cheap. Both can invalidate work downstream if skipped.

**Gate:** `reports/bank-conflict.md` must state the concurrency contract before Phase 2
starts.

### Phase 1 — the dormant mechanism (serial)

Run `mage-kernel-len`.

The highest value-per-effort item in the repo: the per-stage AGE reconfiguration
mechanism appears to already exist in Mage, templated and never instantiated. All three
NTT configs set `kernel_len : 1`, which collapses the config memory to a single entry.
If this works it is a config change, not new RTL.

It may not work — the claim is from a static read of the templates. The agent is
briefed to report that as a finding rather than grind on it.

In parallel: launch `keccak-spm-bridge` for its design phase. It needs no build until
the end and it has a real prerequisite in Phase 0, so starting it early is free.

### Phase 2 — the pipeline (serial, the main event)

Run `mage-chain-pipeline`. Requires the Phase 0 gate.

This is where the 18,406 cycles go away. Capacity is not the constraint — ~12 KB needed
of 80 KB available at U4, worked out in study §3.1 — so the work is a fourth stream,
the pointwise and accumulate mappings, the inverse NTT, and chaining them.

### Phase 3 — the bridge (serial build)

`keccak-spm-bridge` takes the build for integration and measurement.

### Phase 4 — gated, probably skipped

`mage-pe-logic-ops` only if profiling after Phase 2 shows a bitwise bottleneck that is
**not** Keccak. The agent is briefed to check its own gate and stop if it does not open.
Expect it to stop.

## How to launch

One at a time, in the order above:

```
Use the mage-profile-sweep agent.
```

Phase 1 with the design-phase parallelism:

```
Use the mage-kernel-len agent. In parallel, use the keccak-spm-bridge agent for its
design phase only — it must not touch the build until mage-kernel-len has finished.
```

Each agent writes a report under `reports/` and commits on the current branch. None of
them merge or push.

## What would make this plan wrong

Worth stating up front, so it is noticed rather than rationalised:

- If `kernel_len > 1` is dead code in the generator rather than a dormant feature,
  Phase 1 collapses and the reconfiguration problem needs real RTL — which changes the
  effort estimate for making multi-CU worthwhile, and may mean it is not worth it.
- If concurrent external access turns out to be unsafe in a way that cannot be cheaply
  fixed, the chained pipeline still works but loses its overlap, and the Keccak bridge
  needs arbitration it does not currently have.
- The software baseline every speedup is quoted against is weak: the reference
  `montgomery_reduce()` takes an `int64_t` that `rv32imc` emulates. `mage-profile-sweep`
  is briefed to produce a 32-bit-only baseline alongside it. Expect the headline
  multiples to come down, and do not quote the old ones outside the project in the
  meantime.
