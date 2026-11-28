# Counting clock cycles and instructions on CVA6

Based on `digsig/cva6/tests/pqc/baseline/SPHINCS-128f-simple/main.c` (cycles and instructions), `tests/pqc/baseline/ML-DSA-44/main.c` (cycles only) and `tests/app-tests/thash-wots/main.c` (SW vs HW cycles).

## 1. Header

```c
#include "encoding.h"
```

This is the standard RISC-V CSR header. It provides the `read_csr()`, `write_csr()`, `set_csr()` and `clear_csr()` macros, plus the CSR names (`mcycle`, `minstret`, `mcountinhibit`, ...). The CVA6 test flow finds it through `-I../tests/custom/env` (`verif/tests/custom/env/encoding.h`). Nothing else is needed, because the counters are plain CSRs read with `csrr`/`csrw`.

## 2. Counters used

| CSR | Meaning |
|---|---|
| `mcycle` | clock cycles |
| `minstret` | retired instructions |

## 3. Functions and macros used

```c
read_csr(mcycle)               // returns unsigned long (the counter value)
write_csr(mcycle, 0)           // resets the counter
read_csr(minstret)
clear_csr(mcountinhibit, 1);   // make sure the counters are running (see below)
```

## 4. Pattern

Declare the variables:

```c
unsigned cycles_keygen, instr_keygen;
unsigned start_instret_keygen;
```

Enable the counters once at the start of `main()`:

```c
clear_csr(mcountinhibit, 1);
```

Then measure each block:

```c
write_csr(mcycle, 0);                                   // reset cycle counter
start_instret_keygen = (uint32_t)read_csr(minstret);    // snapshot instret

crypto_sign_keypair(pk, sk, keypair_rnd);               // <-- code under test

cycles_keygen = (uint32_t)read_csr(mcycle);
instr_keygen  = (uint32_t)read_csr(minstret) - start_instret_keygen;
printf("Keygen cycles: %u, instructions: %u\n", cycles_keygen, instr_keygen);
```

Instructions are measured as a difference: the code takes a snapshot of `minstret` before the call and subtracts it afterwards. Cycles are measured by resetting `mcycle` to 0 and reading it afterwards. Other tests use the same reset-and-read approach for cycles only (`ML-DSA-44`, and `thash-wots` for SW vs HW comparison).

## 5. Notes and gotchas

- **`mcountinhibit`:** `clear_csr(mcountinhibit, 1)` clears bit 1. That bit is the one that inhibits `mcycle`/`minstret`, so the counters are not frozen.
- **Overhead:** the measurement also includes the few instructions of the CSR accesses themselves. This is negligible for large workloads.
- **32-bit truncation:** the value is cast to `uint32_t`/`unsigned`. This is fine for the tests here, but a very long run could overflow it. Use the full `unsigned long` (64-bit on CV64) if needed.
- **Hardware accelerators:** for SW vs HW comparisons (`thash-wots`), reset `mcycle` before each variant and read it right after. The HW path includes the MMIO writes and the polling for completion (`CA_WAIT_POLL`), so the cycles are end-to-end as seen by the CPU. `minstret` only counts CPU instructions, so HW work does not show up in it.
- **Output:** results are printed with `printf` over UART, so they appear in the simulation log.

## 6. Build and run

- Each test has a `run.sh` (e.g. `bash tests/app-tests/thash-wots/run.sh`), run from the cva6 repo root.
- `run.sh` calls `verif/sim/cva6.py` with the `veri-testharness` (Verilator) simulator. The target is `cv64a6_imac_crypto`, and the `-I../tests/custom/env` include path comes from there.
- Compile flags are `-O2 -g -static -mcmodel=medany -nostartfiles`, with `syscalls.c` and `crt.S` from `tests/custom/common`.
- Compile with the same `-O2` for the baseline and the accelerated versions, otherwise the comparison is not fair.

## Assumption

"The test" means the CVA6 `digsig` tests. The other folders under `cva6-folders` (e.g. `hash-spx`, `hashpqcva6`) may differ slightly.
