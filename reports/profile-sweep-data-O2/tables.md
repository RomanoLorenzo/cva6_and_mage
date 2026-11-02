### Phases (cycles)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| 1. initial SpM write (scatter) [M] | 2,712 | 2,708 | 2,709 | 2,709 | 2,710 | 2,711 |
| 2. stage-independent cfg [M] | 178 | 216 | 294 | 378 | 795 | 985 |
| 3. stage-dependent cfg, 8 layers [M] | 2,531 | 781 | 3,971 | 1,688 | 7,344 | 3,418 |
| 4. START->DONE window, 8 layers [M] | 2,554 | 2,714 | 1,625 | 1,727 | 1,076 | 1,210 |
| 4a. of which T_exec (FSM in EXEC) [M, VCD] | 2,144 | 2,144 | 1,120 | 1,120 | 608 | 608 |
| 4b. of which START/poll overhead [D = 4 - 4a] | 410 | 570 | 505 | 607 | 468 | 602 |
| 4b.i START latency, 8 layers [M, VCD+mcycle] | 211 | 367 | 208 | 388 | 214 | 388 |
| 4b.ii DONE detection latency, 8 layers [M, VCD+mcycle] | 199 | 203 | 297 | 219 | 254 | 214 |
| 5. final SpM read (gather) [M] | 4,119 | 4,119 | 4,118 | 4,119 | 4,118 | 4,119 |
| scatter + gather [D = 1 + 5] | 6,831 | 6,827 | 6,827 | 6,828 | 6,828 | 6,830 |

traced run identical to untraced run (all prof_report fields): U1 Func: True, U1 Raw: True, U2 Func: True, U2 Raw: True, U4 Func: True, U4 Raw: True

### Intervals (cycles)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| T_exec [M, VCD] | 2,144 | 2,144 | 1,120 | 1,120 | 608 | 608 |
| T_kernel = 2+3+4 [D] | 5,263 | 3,711 | 5,890 | 3,793 | 9,215 | 5,613 |
| **T_total** = 1+2+3+4+5 [D] | **12,094** | **10,538** | **12,717** | **10,621** | **16,043** | **12,443** |
| T_kernel legacy = 3+4 (paper, no cfg_static) [D] | 5,085 | 3,495 | 5,596 | 3,415 | 8,420 | 4,628 |
| T_total legacy = 1+3+4+5 (paper, no cfg_static) [D] | 11,916 | 10,322 | 12,423 | 10,243 | 15,248 | 11,458 |

### Outside T_total (one-off / test-only) (cycles)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| twiddle preload [M] | 2,354 | 2,349 | 4,013 | 4,013 | 9,306 | 9,303 |
| Pong poison (test-only) [M] | 1,556 | 1,565 | 1,566 | 1,566 | 1,570 | 1,573 |

### START->DONE split per layer, traced run of the same binary (cycles, layers 0..7)

| config | T_exec per layer [M, VCD] | START latency: t0 -> FSM enters EXEC [M] | DONE latency: FSM enters DONE -> t1 [M] | window [M] |
|---|---|---|---|---|
| U1 Func | [268, 268, 268, 268, 268, 268, 268, 268] | [29, 26, 26, 26, 26, 26, 26, 26] | [31, 24, 24, 24, 24, 24, 24, 24] | [328, 318, 318, 318, 318, 318, 318, 318] |
| U1 Raw | [268, 268, 268, 268, 268, 268, 268, 268] | [41, 48, 49, 48, 43, 49, 48, 41] | [21, 29, 21, 26, 29, 23, 26, 28] | [330, 345, 338, 342, 340, 340, 342, 337] |
| U2 Func | [140, 140, 140, 140, 140, 140, 140, 140] | [26, 26, 26, 26, 26, 26, 26, 26] | [38, 37, 37, 37, 37, 37, 37, 37] | [204, 203, 203, 203, 203, 203, 203, 203] |
| U2 Raw | [140, 140, 140, 140, 140, 140, 140, 140] | [50, 50, 48, 48, 48, 48, 48, 48] | [32, 25, 25, 31, 27, 29, 25, 25] | [222, 215, 213, 219, 215, 217, 213, 213] |
| U4 Func | [76, 76, 76, 76, 76, 76, 76, 76] | [29, 26, 26, 26, 26, 26, 26, 29] | [44, 30, 30, 30, 30, 30, 30, 30] | [149, 132, 132, 132, 132, 132, 132, 135] |
| U4 Raw | [76, 76, 76, 76, 76, 76, 76, 76] | [49, 48, 48, 48, 48, 51, 48, 48] | [31, 26, 23, 34, 26, 27, 23, 24] | [156, 150, 147, 158, 150, 154, 147, 148] |

### Per-layer cost in the profiled run (cycles, layers 0..7)

| config | stage-dependent cfg [M] | START->DONE [M] |
|---|---|---|
| U1 Func | [344, 315, 312, 312, 312, 312, 312, 312] | [328, 318, 318, 318, 318, 318, 318, 318] |
| U1 Raw | [93, 97, 99, 97, 100, 98, 97, 100] | [330, 345, 338, 342, 340, 340, 342, 337] |
| U2 Func | [544, 504, 488, 488, 488, 488, 488, 483] | [204, 203, 203, 203, 203, 203, 203, 203] |
| U2 Raw | [202, 212, 212, 213, 212, 213, 212, 212] | [222, 215, 213, 219, 215, 217, 213, 213] |
| U4 Func | [972, 928, 907, 917, 901, 917, 896, 906] | [149, 132, 132, 132, 132, 132, 132, 135] |
| U4 Raw | [424, 427, 427, 428, 429, 429, 427, 427] | [156, 150, 147, 158, 150, 154, 147, 148] |

### MMIO traffic (commit trace, counts) [M]

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| stage-independent cfg: ctrl stores | 16 | 21 | 24 | 34 | 41 | 61 |
| stage-independent cfg: ctrl loads | 2 | 2 | 4 | 4 | 8 | 8 |
| stage-independent cfg: instructions | 67 | 87 | 111 | 141 | 418 | 474 |
| stage-dependent cfg: ctrl stores (8 layers) | 264 | 112 | 384 | 216 | 752 | 424 |
| stage-dependent cfg: ctrl loads (8 layers) | 0 | 0 | 0 | 0 | 0 | 0 |
| stage-dependent cfg: instructions (8 layers) | 928 | 385 | 1,576 | 672 | 3,256 | 1,193 |
| START->DONE: STATUS polls (8 layers) | 183 | 181 | 103 | 97 | 56 | 54 |
| scatter: SpM stores | 256 | 256 | 256 | 256 | 256 | 256 |
| gather: SpM loads | 256 | 256 | 256 | 256 | 256 | 256 |

### Software baselines (cycles, same binary, CVA6 cv32a60x) [M]

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| A2. reference ntt(), int64_t montgomery, whole-file -O2 | 49,958 | 49,951 | 49,951 | 49,953 | 49,954 | 49,953 |
| B2. 32-bit-only ntt32() (mul/mulh), whole-file -O2 | 30,092 | 30,085 | 30,059 | 30,081 | 29,891 | 30,015 |
| C2. 32-bit-only ntt32_o2(), whole-file -O2 (+ optimize(O2) attribute) | 29,728 | 29,780 | 29,771 | 29,735 | 29,896 | 29,819 |
| D2. int64_t ntt_ref_o2(), whole-file -O2 (+ optimize(O2) attribute) | 49,994 | 49,984 | 49,956 | 49,992 | 49,918 | 49,999 |
| B2/C2/D2 mismatches vs A2 | 0/0/0 | 0/0/0 | 0/0/0 | 0/0/0 | 0/0/0 | 0/0/0 |
| HW mismatches vs A2 | 0 | 0 | 0 | 0 | 0 | 0 |
| hw_out / gold_out mismatches vs host NTT (trace) [M] | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 | 0/0 |

### Speedup on T_total (D = baseline / T_total)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| vs A2 (int64, -O2) | 4.13x | 4.74x | 3.93x | 4.70x | 3.11x | 4.01x |
| vs B2 (32-bit, -O2) | 2.49x | 2.85x | 2.36x | 2.83x | 1.86x | 2.41x |
| vs C2 (32-bit, -O2) | 2.46x | 2.83x | 2.34x | 2.80x | 1.86x | 2.40x |
| vs D2 (int64, -O2) | 4.13x | 4.74x | 3.93x | 4.71x | 3.11x | 4.02x |

