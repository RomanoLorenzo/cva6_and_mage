## per-kind T_exec (VCD, II=2 builds)
U1: FWD [268] x40 = 10720, PWA [524] x5 = 2620, RED [267] x1 = 267, INV [269] x8 = 2152, SCL [524] x1 = 524
U2: FWD [140] x40 = 5600, PWA [268] x5 = 1340, RED [139] x1 = 139, INV [141] x8 = 1128, SCL [268] x1 = 268
U4: FWD [76] x40 = 3040, PWA [140] x5 = 700, RED [75] x1 = 75, INV [77] x8 = 616, SCL [140] x1 = 140

## main table
| U | II | S write | S cfg | S START->DONE | S T_exec | A write | R cfg | R START->DONE | R T_exec | read | R T_kernel | R T_total | per-poly T_exec | per-poly T_kernel | per-poly T_total | SW per poly | x T_total | x T_kernel | x T_exec | hw_errs | sw_errs |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2 | 11490 | 3692 | 13534 | 10720 | 11539 | 1530 | 6650 | 5563 | 2883 | 8180 | 22602 | 7350 | 11051 | 27388 | 90149 | 3.29 | 8.16 | 12.3 | 0 | 0 |
| 1 | 1* | 11493 | 3726 | 8528 | - | 11537 | 1555 | 4958 | - | 2884 | 6513 | 20934 | - | 8555 | 24892 | 90149 | 3.62 | 10.54 | - | 0 | 0 |
| 2 | 2 | 11492 | 7627 | 9025 | 5600 | 11532 | 3068 | 4028 | 2875 | 2881 | 7096 | 21509 | 3808 | 9871 | 26200 | 89884 | 3.43 | 9.11 | 23.6 | 0 | 0 |
| 2 | 1* | 11486 | 7633 | 6281 | - | 11530 | 3102 | 3236 | - | 2885 | 6338 | 20753 | - | 8657 | 24986 | 89884 | 3.60 | 10.38 | - | 0 | 0 |
| 4 | 2 | 11484 | 15383 | 6365 | 3040 | 11532 | 6300 | 2854 | 1531 | 2883 | 9154 | 23569 | 2038 | 12779 | 29108 | 89729 | 3.08 | 7.02 | 44.0 | 0 | 0 |
| 4 | 1* | 11484 | 15368 | 5233 | - | 11530 | 6322 | 2412 | - | 2882 | 8734 | 23146 | - | 12168 | 28494 | 89729 | 3.15 | 7.37 | - | 0 | 0 |

## R-phase by kernel kind (cfg / START->DONE / T_exec)
U1 II=2: PWA 339/2993/2620; RED 155/342/267; INV 868/2711/2152; SCL 168/604/524; writes S=509 R=209
U1 II=1*: PWA 348/1674/-; RED 151/222/-; INV 885/2714/-; SCL 171/348/-; writes S=510 R=211
U2 II=2: PWA 734/1713/1340; RED 320/222/139; INV 1672/1751/1128; SCL 342/342/268; writes S=999 R=406
U2 II=1*: PWA 737/1109/-; RED 322/144/-; INV 1693/1762/-; SCL 350/221/-; writes S=1000 R=408
U4 II=2: PWA 1597/1131/700; RED 650/148/75; INV 3368/1356/616; SCL 685/219/140; writes S=1904 R=787
U4 II=1*: PWA 1601/786/-; RED 652/128/-; INV 3371/1348/-; SCL 698/150/-; writes S=1905 R=789

## software baseline (same binary, -O2, 32-bit), cycles
U1: sw_s (5 x ntt32) 148453, sw_r (pw_acc + reduce + invntt32) 65407, sw_r with int64 montgomery_reduce 117691
U1_ii1: sw_s (5 x ntt32) 148453, sw_r (pw_acc + reduce + invntt32) 65407, sw_r with int64 montgomery_reduce 117691
U2: sw_s (5 x ntt32) 148455, sw_r (pw_acc + reduce + invntt32) 65142, sw_r with int64 montgomery_reduce 117572
U2_ii1: sw_s (5 x ntt32) 148455, sw_r (pw_acc + reduce + invntt32) 65142, sw_r with int64 montgomery_reduce 117572
U4: sw_s (5 x ntt32) 148361, sw_r (pw_acc + reduce + invntt32) 65002, sw_r with int64 montgomery_reduce 117737
U4_ii1: sw_s (5 x ntt32) 148361, sw_r (pw_acc + reduce + invntt32) 65002, sw_r with int64 montgomery_reduce 117737
