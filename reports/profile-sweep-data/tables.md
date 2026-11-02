### Phases (cycles)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| 1. initial SpM write (scatter) [M] | 8,866 | 8,892 | 8,866 | 8,881 | 8,865 | 8,862 |
| 2. stage-independent cfg [M] | 594 | 710 | 982 | 1,297 | 3,031 | 3,476 |
| 3. stage-dependent cfg, 8 layers [M] | 7,270 | 1,138 | 11,936 | 2,079 | 23,388 | 3,998 |
| 4. START->DONE window, 8 layers [M] | 2,910 | 2,769 | 2,081 | 1,742 | 1,546 | 1,224 |
| 4a. of which T_exec (FSM in EXEC) [M, VCD] | 2,144 | 2,144 | 1,120 | 1,120 | 608 | 608 |
| 4b. of which START/poll overhead [D = 4 - 4a] | 766 | 625 | 961 | 622 | 938 | 616 |
| 4b.i START latency, 8 layers [M, VCD+mcycle] | 420 | 282 | 423 | 286 | 432 | 289 |
| 4b.ii DONE detection latency, 8 layers [M, VCD+mcycle] | 346 | 343 | 538 | 336 | 506 | 327 |
| 5. final SpM read (gather) [M] | 9,520 | 9,517 | 9,520 | 9,520 | 9,520 | 9,524 |
| scatter + gather [D = 1 + 5] | 18,386 | 18,409 | 18,386 | 18,401 | 18,385 | 18,386 |

traced run identical to untraced run (all prof_report fields): U1 Func: True, U1 Raw: True, U2 Func: True, U2 Raw: True, U4 Func: True, U4 Raw: True

### Intervals (cycles)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| T_exec [M, VCD] | 2,144 | 2,144 | 1,120 | 1,120 | 608 | 608 |
| T_kernel = 2+3+4 [D] | 10,774 | 4,617 | 14,999 | 5,118 | 27,965 | 8,698 |
| **T_total** = 1+2+3+4+5 [D] | **29,160** | **23,026** | **33,385** | **23,519** | **46,350** | **27,084** |
| T_kernel legacy = 3+4 (paper, no cfg_static) [D] | 10,180 | 3,907 | 14,017 | 3,821 | 24,934 | 5,222 |
| T_total legacy = 1+3+4+5 (paper, no cfg_static) [D] | 28,566 | 22,316 | 32,403 | 22,222 | 43,319 | 23,608 |

### Outside T_total (one-off / test-only) (cycles)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| twiddle preload [M] | 8,672 | 8,673 | 14,815 | 14,818 | 34,186 | 34,199 |
| Pong poison (test-only) [M] | 6,504 | 6,583 | 6,682 | 6,685 | 6,765 | 6,761 |

### START->DONE split per layer, traced run of the same binary (cycles, layers 0..7)

| config | T_exec per layer [M, VCD] | START latency: t0 -> FSM enters EXEC [M] | DONE latency: FSM enters DONE -> t1 [M] | window [M] |
|---|---|---|---|---|
| U1 Func | [268, 268, 268, 268, 268, 268, 268, 268] | [56, 52, 52, 52, 52, 52, 52, 52] | [52, 42, 42, 42, 42, 42, 42, 42] | [376, 362, 362, 362, 362, 362, 362, 362] |
| U1 Raw | [268, 268, 268, 268, 268, 268, 268, 268] | [36, 35, 36, 35, 35, 35, 35, 35] | [45, 42, 39, 44, 43, 44, 44, 42] | [349, 345, 343, 347, 346, 347, 347, 345] |
| U2 Func | [140, 140, 140, 140, 140, 140, 140, 140] | [56, 52, 52, 52, 52, 52, 52, 55] | [83, 65, 65, 65, 65, 65, 65, 65] | [279, 257, 257, 257, 257, 257, 257, 260] |
| U2 Raw | [140, 140, 140, 140, 140, 140, 140, 140] | [36, 35, 39, 35, 35, 35, 35, 36] | [45, 44, 40, 42, 42, 43, 33, 47] | [221, 219, 219, 217, 217, 218, 208, 223] |
| U4 Func | [76, 76, 76, 76, 76, 76, 76, 76] | [58, 53, 55, 55, 55, 52, 52, 52] | [63, 74, 64, 64, 64, 59, 59, 59] | [197, 203, 195, 195, 195, 187, 187, 187] |
| U4 Raw | [76, 76, 76, 76, 76, 76, 76, 76] | [35, 36, 35, 36, 36, 36, 36, 39] | [39, 44, 44, 46, 44, 32, 32, 46] | [150, 156, 155, 158, 156, 144, 144, 161] |

### Per-layer cost in the profiled run (cycles, layers 0..7)

| config | stage-dependent cfg [M] | START->DONE [M] |
|---|---|---|
| U1 Func | [991, 906, 892, 895, 894, 897, 896, 899] | [376, 362, 362, 362, 362, 362, 362, 362] |
| U1 Raw | [133, 139, 140, 140, 144, 146, 146, 150] | [349, 345, 343, 347, 346, 347, 347, 345] |
| U2 Func | [1624, 1489, 1466, 1477, 1473, 1479, 1475, 1453] | [279, 257, 257, 257, 257, 257, 257, 260] |
| U2 Raw | [248, 259, 263, 263, 265, 268, 263, 250] | [221, 219, 219, 217, 217, 218, 208, 223] |
| U4 Func | [3068, 2980, 2960, 2956, 2962, 2958, 2754, 2750] | [197, 203, 195, 195, 195, 187, 187, 187] |
| U4 Raw | [489, 503, 500, 504, 508, 524, 485, 485] | [150, 156, 155, 158, 156, 144, 144, 161] |

### MMIO traffic (commit trace, counts) [M]

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| stage-independent cfg: ctrl stores | 16 | 21 | 24 | 34 | 41 | 61 |
| stage-independent cfg: ctrl loads | 2 | 2 | 4 | 4 | 8 | 8 |
| stage-independent cfg: instructions | 267 | 328 | 477 | 631 | 1,583 | 1,820 |
| stage-dependent cfg: ctrl stores (8 layers) | 264 | 112 | 384 | 216 | 752 | 424 |
| stage-dependent cfg: ctrl loads (8 layers) | 0 | 0 | 0 | 0 | 0 | 0 |
| stage-dependent cfg: instructions (8 layers) | 3,454 | 624 | 6,107 | 1,123 | 12,273 | 2,122 |
| START->DONE: STATUS polls (8 layers) | 64 | 144 | 40 | 78 | 24 | 46 |
| scatter: SpM stores | 256 | 256 | 256 | 256 | 256 | 256 |
| gather: SpM loads | 256 | 256 | 256 | 256 | 256 | 256 |

### Software baselines (cycles, same binary, CVA6 cv32a60x) [M]

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| A. reference ntt(), int64_t montgomery, -O0 | 181,211 | 181,460 | 181,458 | 181,470 | 181,458 | 181,469 |
| B. 32-bit-only (mul/mulh), -O0 | 155,659 | 155,905 | 156,001 | 155,605 | 155,664 | 155,725 |
| C. 32-bit-only (mul/mulh), -O2 | 29,900 | 29,841 | 29,750 | 29,974 | 29,942 | 29,914 |
| D. reference int64_t arithmetic, -O2 | 49,827 | 50,016 | 50,012 | 49,910 | 49,873 | 49,908 |
| B/C/D mismatches vs A | 0/0/0 | 0/0/0 | 0/0/0 | 0/0/0 | 0/0/0 | 0/0/0 |
| HW mismatches vs A | 0 | 0 | 0 | 0 | 0 | 0 |

### Speedup on T_total (D = baseline / T_total)

| | U1 Func | U1 Raw | U2 Func | U2 Raw | U4 Func | U4 Raw |
|---|---:|---:|---:|---:|---:|---:|
| vs A (reference, weak) | 6.21x | 7.88x | 5.44x | 7.72x | 3.91x | 6.70x |
| vs B (32-bit, -O0) | 5.34x | 6.77x | 4.67x | 6.62x | 3.36x | 5.75x |
| vs C (32-bit, -O2) | 1.03x | 1.30x | 0.89x | 1.27x | 0.65x | 1.10x |
| vs D (int64, -O2) | 1.71x | 2.17x | 1.50x | 2.12x | 1.08x | 1.84x |

