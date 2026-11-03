#!/usr/bin/env python3
# Copyright 2026 Politecnico di Torino.
# SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
#
# File: make_chain.py
# Description: Generator of the chained A*s test (reports/chain-pipeline.md).
#
#   One output polynomial of A*s (ML-DSA-65: l = 5) computed inside the Mage
#   scratchpad, exactly as the reference does it in keygen:
#       s_hat_j = ntt(s_j)                                 (j = 0..4, once per s)
#       w       = sum_j montgomery(A_j * s_hat_j)          (polyvecl_pointwise_acc)
#       w       = reduce32(w)                              (polyveck_reduce)
#       t       = invntt_tomont(w)                         (polyveck_invntt_tomont)
#   Between the input writes (s, A) and the final read of t nothing leaves the SpM.
#
#   Kernels (all at REG_GEN_CFG II field = 1, like the verified NTT):
#     FWD  forward NTT layer: the verified ntt{U}u configuration, at a slot offset
#     PWA  acc + mont(A_j * s_hat_j): the forward-NTT PE configuration unchanged;
#          a = acc (or constant 0 for j = 0), b = s_hat_j, zeta = A_j (twiddle stream)
#     RED  reduce32: new 4-PE row mapping, 2 coefficients per CU per iteration
#     INV  Gentleman-Sande layer of invntt_tomont: new 8-PE mapping
#     SCL  mont(f * x), f = 41978: forward PE configuration, b-operand constant
#
#   Everything that is configuration is computed here and emitted as straight-line
#   register writes ("Raw" style). Only registers whose value changes are written.
#   The host golden model below is the reference algorithm with int32 wrap-around.
#
# Usage: python3 make_chain.py   (writes chain{1,2,4}u{,_dbg}/chain*.c)

import pathlib
import random

HERE = pathlib.Path(__file__).resolve().parent
MT = HERE.parent

N = 256
Q = 8380417
QINV = 58728449
F_SCALE = 41978           # mont^2 / 256, invntt_tomont
L_POLYS = 5               # ML-DSA-65: l = 5
ETA = 4

ZETAS = [
    0, 25847, -2608894, -518909, 237124, -777960, -876248, 466468,
    1826347, 2353451, -359251, -2091905, 3119733, -2884855, 3111497, 2680103,
    2725464, 1024112, -1079900, 3585928, -549488, -1119584, 2619752, -2108549,
    -2118186, -3859737, -1399561, -3277672, 1757237, -19422, 4010497, 280005,
    2706023, 95776, 3077325, 3530437, -1661693, -3592148, -2537516, 3915439,
    -3861115, -3043716, 3574422, -2867647, 3539968, -300467, 2348700, -539299,
    -1699267, -1643818, 3505694, -3821735, 3507263, -2140649, -1600420, 3699596,
    811944, 531354, 954230, 3881043, 3900724, -2556880, 2071892, -2797779,
    -3930395, -1528703, -3677745, -3041255, -1452451, 3475950, 2176455, -1585221,
    -1257611, 1939314, -4083598, -1000202, -3190144, -3157330, -3632928, 126922,
    3412210, -983419, 2147896, 2715295, -2967645, -3693493, -411027, -2477047,
    -671102, -1228525, -22981, -1308169, -381987, 1349076, 1852771, -1430430,
    -3343383, 264944, 508951, 3097992, 44288, -1100098, 904516, 3958618,
    -3724342, -8578, 1653064, -3249728, 2389356, -210977, 759969, -1316856,
    189548, -3553272, 3159746, -1851402, -2409325, -177440, 1315589, 1341330,
    1285669, -1584928, -812732, -1439742, -3019102, -3881060, -3628969, 3839961,
    2091667, 3407706, 2316500, 3817976, -3342478, 2244091, -2446433, -3562462,
    266997, 2434439, -1235728, 3513181, -3520352, -3759364, -1197226, -3193378,
    900702, 1859098, 909542, 819034, 495491, -1613174, -43260, -522500,
    -655327, -3122442, 2031748, 3207046, -3556995, -525098, -768622, -3595838,
    342297, 286988, -2437823, 4108315, 3437287, -3342277, 1735879, 203044,
    2842341, 2691481, -2590150, 1265009, 4055324, 1247620, 2486353, 1595974,
    -3767016, 1250494, 2635921, -3548272, -2994039, 1869119, 1903435, -1050970,
    -1333058, 1237275, -3318210, -1430225, -451100, 1312455, 3306115, -1962642,
    -1279661, 1917081, -2546312, -1374803, 1500165, 777191, 2235880, 3406031,
    -542412, -2831860, -1671176, -1846953, -2584293, -3724270, 594136, -3776993,
    -2013608, 2432395, 2454455, -164721, 1957272, 3369112, 185531, -1207385,
    -3183426, 162844, 1616392, 3014001, 810149, 1652634, -3694233, -1799107,
    -3038916, 3523897, 3866901, 269760, 2213111, -975884, 1717735, 472078,
    -426683, 1723600, -1803090, 1910376, -1667432, -1104333, -260646, -3833893,
    -2939036, -2235985, -420899, -2286327, 183443, -976891, 1612842, -3545687,
    -554416, 3919660, -48306, -1362209, 3937738, 1400424, -846154, 1976782,
]


# --------------------------------------------------------------------------
# Host golden model: the Dilithium reference with C int32 semantics
# --------------------------------------------------------------------------
def i32(x):
    x &= 0xFFFFFFFF
    return x - (1 << 32) if x & 0x80000000 else x


def mont(a):            # montgomery_reduce(int64_t a)
    t = i32(i32(a) * QINV)
    return i32((a - t * Q) >> 32)


def ntt(a):
    a = list(a)
    k = 0
    ln = 128
    while ln > 0:
        start = 0
        while start < N:
            k += 1
            z = ZETAS[k]
            for j in range(start, start + ln):
                t = mont(z * a[j + ln])
                a[j + ln] = i32(a[j] - t)
                a[j] = i32(a[j] + t)
            start += 2 * ln
        ln >>= 1
    return a


def invntt_layers(a):
    """invntt_tomont, returning the state after each of the 8 layers and after scaling."""
    a = list(a)
    out = []
    k = 256
    ln = 1
    while ln < N:
        start = 0
        while start < N:
            k -= 1
            z = -ZETAS[k]
            for j in range(start, start + ln):
                t = a[j]
                a[j] = i32(t + a[j + ln])
                a[j + ln] = i32(t - a[j + ln])
                a[j + ln] = mont(z * a[j + ln])
            start += 2 * ln
        out.append(list(a))
        ln <<= 1
    out.append([mont(F_SCALE * x) for x in a])
    return out


def reduce32(a):
    t = i32(a + (1 << 22)) >> 23
    return i32(a - t * Q)


def itw_table():
    """itw[p], p in [m, 2m) with m = 128/len: -zetas[3m - 1 - p]. Same index rule as
    the forward table, so the inverse layer of length len uses the forward AGE pattern."""
    t = [0] * N
    m = 1
    while m <= 128:
        for p in range(m, 2 * m):
            t[p] = -ZETAS[3 * m - 1 - p]
        m <<= 1
    return t


def golden(seed=20261103):
    rnd = random.Random(seed)
    s = [[rnd.randint(-ETA, ETA) for _ in range(N)] for _ in range(L_POLYS)]
    A = [[rnd.randrange(Q) for _ in range(N)] for _ in range(L_POLYS)]
    shat = [ntt(p) for p in s]
    acc = []
    w = [0] * N
    for j in range(L_POLYS):
        prod = [mont(A[j][i] * shat[j][i]) for i in range(N)]
        w = prod if j == 0 else [i32(w[i] + prod[i]) for i in range(N)]
        acc.append(list(w))
    red = [reduce32(x) for x in w]
    inv = invntt_layers(red)
    return dict(s=s, A=A, shat=shat, acc=acc, red=red, inv=inv, t=inv[8])


# --------------------------------------------------------------------------
# Mage encodings (mage.h, agu_pkg.sv)
# --------------------------------------------------------------------------
OP = dict(NOP=0x00, MUL=0x01, SUB=0x02, LSH=0x03, LRSH=0x04, ARSH=0x05, ACC=0x09,
          ADD=0x0A, FW_A=0x0B, FW_B=0x0C, MULH=0x0D)
MX = dict(CONST=0x0, MEM0=0x1, MEM1=0x2, MEM2=0x3, UP=0x4, LEFT=0x5, RIGHT=0x6, DOWN=0x7,
          NW=0x8, NE=0x9, SE=0xA, SW=0xB, SELF=0xC, DELAY=0xD)
DOPS = dict(NONE=0x0, RES=0x1, OPA=0x2, OPB=0x3, DELAY=0x4, INPUT=0x5)
DN = dict(UP=0, LEFT=1, RIGHT=2, DOWN=3, NW=4, NE=5, SE=6, SW=7)


def pe(op, a=0, b=0, d_fu=0, d_op="NONE", d_fwd=0, d_in=0, depth=1):
    """MAGE_BUILD_PE_CFG_EXT. Names are resolved through the tables above."""
    def mx(v):
        return MX[v] if isinstance(v, str) else v

    def dn(v):
        return DN[v] if isinstance(v, str) else v
    return ((mx(a) & 0xF) | ((mx(b) & 0xF) << 4) | ((OP[op] & 0x1F) << 8) |
            ((dn(d_fu) & 0x7) << 13) | ((DOPS[d_op] & 0x7) << 16) | ((dn(d_fwd) & 0x7) << 19) |
            ((mx(d_in) & 0xF) << 22) | (((depth - 1) & 0x3) << 26))


def age(iv_const, lns, n_banks, bank_start, rf):
    assert 0 <= iv_const < 256 and 0 <= rf < 16
    return ((1 << 31) | (iv_const << 15) | (lns << 13) | (bank_start << 9) |
            (n_banks << 7) | (4 << 4) | rf)


def strides(s0=0, s1=0, s2=0, s3=0):
    for s in (s0, s1, s2, s3):
        assert 0 <= s < 256
    return s0 | (s1 << 8) | (s2 << 16) | (s3 << 24)


IV3 = 4                   # loop 3 is held constant at 4: offset = 4 * stride3
SLOT = 64                 # stride3 of one 256-word slot (4 * 64 = 256)
OFF_ITW = 64              # inverse twiddles at rows 256..511 of each twiddle bank
OFF_A = 128               # A_j at rows 512..767 of the twiddle banks


def stage_addr(U, st):
    """Forward NTT layer st (len = 128 >> st): the address pattern of the verified
    ntt{U}u.c configureStage(). Returns flb, s0, s1, z0, z1, upper[u], lower[u], zeta[u]."""
    J = 1 << (7 - st)
    if J >= U:
        L0, L1 = J // U, 128 // J
        return (((L1 - 1) << 8) | (L0 - 1), U, 0 if st == 0 else 2 * J, 0, 1,
                [u for u in range(U)], [J + u for u in range(U)], [1 << st] * U)
    if U == 2 and st == 7:
        return 63, 4, 0, 2, 0, [0, 2], [1, 3], [128, 129]
    if U == 4 and st == 6:
        return 31, 8, 0, 2, 0, [0, 1, 4, 5], [2, 3, 6, 7], [64, 64, 65, 65]
    if U == 4 and st == 7:
        return 31, 8, 0, 4, 0, [0, 2, 4, 6], [1, 3, 5, 7], [128, 129, 130, 131]
    raise ValueError((U, st))


class Cfg:
    """Per-U register model. Emits C for the writes that change the register file."""

    def __init__(self, U, ii1=False):
        self.U = U
        self.ii1 = ii1                           # True: FWD/PWA/RED/SCL at reg_II = 0 (II = 1)
        self.nb = {1: 1, 2: 2, 4: 3}[U]          # n_banks field of a 2U-bank stream
        self.n_age = 5 * U
        self.rows = 2 * U
        self.state = {}

    # AGE indices and PE input selectors
    def win_age(self, w, r):                     # w: 0 = Ping, 1 = Pong; r = PE row
        return (0 if w == 0 else 2 * self.U) + r

    def tw_age(self, u):
        return 4 * self.U + u

    @staticmethod
    def mem(w):
        return "MEM0" if w == 0 else "MEM1"

    # ---- register file -----------------------------------------------------
    def _set(self, regs, key, val):
        regs[key] = val

    def emit(self, regs):
        out = []
        for key in sorted(regs, key=str):
            val = regs[key]
            if self.state.get(key) == val:
                continue
            self.state[key] = val
            out.append(f"  CW({self.reg_expr(key)}, 0x{val:08X}U);")
        return out

    @staticmethod
    def reg_expr(key):
        kind = key[0]
        if kind == "FLB":
            return "MAGE_FLB_HWL_REG_OFFSET"
        if kind == "STR":
            return f"MAGE_STRIDES_0_REG_OFFSET + {4 * key[1]}U"
        if kind == "AGE":
            return f"MAGE_CFG_MAGE_AGE_0_REG_OFFSET + {4 * key[1]}U"
        if kind == "PE":
            return f"MAGE_CFG_PE_00_REG_OFFSET + {4 * (4 * key[1] + key[2])}U"
        if kind == "K":
            return f"MAGE_PEA_CONSTANTS_0_REG_OFFSET + {4 * (4 * key[1] + key[2])}U"
        if kind == "OUT":
            return "MAGE_OUT_PEA_SEL_REG_OFFSET"
        if kind == "GEN":
            return "MAGE_GEN_CFG_REG_OFFSET"
        raise KeyError(key)

    def base_regs(self, needs_ii2=False):
        """Every kernel writes the full set: unused AGEs/strides are 0.
        REG_GEN_CFG[3:0] is reg_II = II - 1 (hwlp.sv); the verified NTT uses 1, i.e. II = 2."""
        regs = {}
        regs[("GEN",)] = (1 << 18) | (1 if (needs_ii2 or not self.ii1) else 0)
        for i in range(self.n_age):
            regs[("AGE", i)] = 0
            regs[("STR", i)] = 0
        return regs

    def out_sel(self, odd_col):
        v = 0
        for p in range(4 * self.U):              # Ping and Pong ports; port p -> row p % 2U
            col = odd_col if (p % self.rows) % 2 else 3
            v |= col << (2 * p)
        return v

    # ---- PE groups -----------------------------------------------------------
    def fwd_pes(self, regs, u, m, a_const=False, b_const=False):
        """Forward-NTT butterfly (verified ntt{U}u mapping): out(r0,3) = a + mont(b*z),
        out(r1,3) = a - mont(b*z). a = row r0 port, b = row r1 port, z = MEM_IN_2."""
        r0, r1 = 2 * u, 2 * u + 1
        bz = "CONST" if b_const else "MEM2"
        regs[("PE", r0, 0)] = pe("NOP", m, 0, 0, "INPUT", 0, "CONST" if a_const else m, 1)
        regs[("PE", r1, 0)] = pe("MUL", m, bz, 0, "DELAY", "UP", 0, 1)
        regs[("PE", r1, 1)] = pe("MULH", m, bz, 0, "DELAY", "LEFT", 0, 1)
        regs[("PE", r0, 1)] = pe("MUL", "SW", "CONST", 0, "INPUT", 0, "DOWN", 1)
        regs[("PE", r0, 2)] = pe("MULH", "LEFT", "CONST", 0, "DELAY", "LEFT", 0, 1)
        regs[("PE", r1, 2)] = pe("SUB", "DELAY", "UP", "UP", "DELAY", "LEFT", 0, 1)
        regs[("PE", r0, 3)] = pe("ADD", "DELAY", "SW", "SW", "NONE", 0, 0, 1)
        regs[("PE", r1, 3)] = pe("SUB", "DELAY", "LEFT", "LEFT", "NONE", 0, 0, 1)
        regs[("K", r0, 1)] = QINV
        regs[("K", r0, 2)] = Q
        if a_const:
            regs[("K", r0, 0)] = 0
        if b_const:
            regs[("K", r1, 0)] = F_SCALE
            regs[("K", r1, 1)] = F_SCALE

    def inv_pes(self, regs, u, m):
        """Gentleman-Sande butterfly at II = 2. a = row r0 port, b = row r1 port,
        z = MEM_IN_2 loaded 2 cycles later. out(r1,2) = a + b @6,
        out(r0,3) = mont(z * (a - b)) @6."""
        r0, r1 = 2 * u, 2 * u + 1
        regs[("PE", r0, 0)] = pe("SUB", m, "DELAY", "DOWN", "DELAY", "DOWN", 0, 3)     # d = a - b; delay b +3
        regs[("PE", r1, 0)] = pe("MULH", "UP", "MEM2", 0, "INPUT", 0, m, 1)           # hi = mulh(d, z); delay b
        regs[("PE", r0, 1)] = pe("MUL", "LEFT", "MEM2", 0, "INPUT", 0, m, 4)          # lo = d * z; delay a +4
        regs[("PE", r0, 2)] = pe("MUL", "LEFT", "CONST", 0, "NONE", 0, 0, 1)          # t = lo * QINV
        regs[("PE", r1, 3)] = pe("MULH", "NW", "CONST", 0, "NONE", 0, 0, 1)           # th = mulh(t, Q)
        regs[("PE", r1, 1)] = pe("FW_A", "DELAY", 0, "NW", "INPUT", 0, "LEFT", 1)      # b @5; delay hi
        regs[("PE", r1, 2)] = pe("ADD", "DELAY", "LEFT", "NW", "DELAY", "LEFT", 0, 1)  # s = a + b; fwd hi
        regs[("PE", r0, 3)] = pe("SUB", "DELAY", "DOWN", "SW", "NONE", 0, 0, 1)       # r = hi - th
        regs[("K", r0, 2)] = QINV
        regs[("K", r1, 3)] = Q

    def red_pes(self, regs, u, m):
        """reduce32 on both rows: t = (x + 2^22) >> 23; out(r,3) = x - t*Q @4."""
        for r in (2 * u, 2 * u + 1):
            regs[("PE", r, 0)] = pe("ADD", m, "CONST", 0, "INPUT", 0, m, 1)
            regs[("PE", r, 1)] = pe("ARSH", "LEFT", "CONST", 0, "DELAY", "LEFT", 0, 1)
            regs[("PE", r, 2)] = pe("MUL", "LEFT", "CONST", 0, "DELAY", "LEFT", 0, 1)
            regs[("PE", r, 3)] = pe("SUB", "DELAY", "LEFT", "LEFT", "NONE", 0, 0, 1)
            regs[("K", r, 0)] = 1 << 22
            regs[("K", r, 1)] = 23
            regs[("K", r, 2)] = Q

    # ---- kernels -------------------------------------------------------------
    def k_fwd(self, st, X, sx, Y, sy):
        U = self.U
        flb, s0, s1, z0, z1, bu, bl, bz = stage_addr(U, st)
        regs = self.base_regs()
        regs[("FLB",)] = flb | (IV3 << 24)
        for u in range(U):
            r0, r1 = 2 * u, 2 * u + 1
            for r, b in ((r0, bu[u]), (r1, bl[u])):
                regs[("AGE", self.win_age(X, r))] = age(b, 1, self.nb, 0, 0)
                regs[("STR", self.win_age(X, r))] = strides(s0, s1, 0, SLOT * sx)
                regs[("AGE", self.win_age(Y, r))] = age(b, 0, self.nb, 0, 7)
                regs[("STR", self.win_age(Y, r))] = strides(s0, s1, 0, SLOT * sy)
            regs[("AGE", self.tw_age(u))] = age(bz[u], 1, 0, u, 0)
            regs[("STR", self.tw_age(u))] = strides(z0, z1, 0, 0)
            self.fwd_pes(regs, u, self.mem(X))
        regs[("OUT",)] = self.out_sel(3)
        return regs

    def k_inv(self, layer, X, sx, Y, sy):
        """Inverse layer `layer` (len = 1 << layer) = forward address pattern of
        st = 7 - layer, twiddles from the itw table, store roles swapped."""
        U = self.U
        flb, s0, s1, z0, z1, bu, bl, bz = stage_addr(U, 7 - layer)
        regs = self.base_regs(needs_ii2=True)      # the GS mapping relies on the 2-cycle operand hold
        regs[("FLB",)] = flb | (IV3 << 24)
        for u in range(U):
            r0, r1 = 2 * u, 2 * u + 1
            regs[("AGE", self.win_age(X, r0))] = age(bu[u], 1, self.nb, 0, 0)
            regs[("AGE", self.win_age(X, r1))] = age(bl[u], 1, self.nb, 0, 0)
            regs[("AGE", self.win_age(Y, r0))] = age(bl[u], 0, self.nb, 0, 8)   # r = mont(z(a-b)) -> j+len
            regs[("AGE", self.win_age(Y, r1))] = age(bu[u], 0, self.nb, 0, 8)   # s = a + b      -> j
            for r in (r0, r1):
                regs[("STR", self.win_age(X, r))] = strides(s0, s1, 0, SLOT * sx)
                regs[("STR", self.win_age(Y, r))] = strides(s0, s1, 0, SLOT * sy)
            regs[("AGE", self.tw_age(u))] = age(bz[u], 1, 0, u, 2)
            regs[("STR", self.tw_age(u))] = strides(z0, z1, 0, OFF_ITW)
            self.inv_pes(regs, u, self.mem(X))
        regs[("OUT",)] = self.out_sel(2)
        return regs

    def k_pwa(self, X, sacc, ss, Y, sd):
        """acc' = acc + mont(A * s_hat). sacc = None for the first term (acc = 0)."""
        U = self.U
        regs = self.base_regs()
        regs[("FLB",)] = (N // U - 1) | (IV3 << 24)
        for u in range(U):
            r0, r1 = 2 * u, 2 * u + 1
            if sacc is not None:
                regs[("AGE", self.win_age(X, r0))] = age(u, 1, self.nb, 0, 0)
                regs[("STR", self.win_age(X, r0))] = strides(U, 0, 0, SLOT * sacc)
            regs[("AGE", self.win_age(X, r1))] = age(u, 1, self.nb, 0, 0)
            regs[("STR", self.win_age(X, r1))] = strides(U, 0, 0, SLOT * ss)
            regs[("AGE", self.win_age(Y, r0))] = age(u, 0, self.nb, 0, 7)
            regs[("STR", self.win_age(Y, r0))] = strides(U, 0, 0, SLOT * sd)
            regs[("AGE", self.tw_age(u))] = age(0, 1, 0, u, 0)
            regs[("STR", self.tw_age(u))] = strides(1, 0, 0, OFF_A)
            self.fwd_pes(regs, u, self.mem(X), a_const=(sacc is None))
        regs[("OUT",)] = self.out_sel(3)
        return regs

    def k_red(self, X, sx, Y, sy):
        U = self.U
        flb, s0, s1, _, _, bu, bl, _ = stage_addr(U, 0)
        regs = self.base_regs()
        regs[("FLB",)] = flb | (IV3 << 24)
        for u in range(U):
            for r, b in ((2 * u, bu[u]), (2 * u + 1, bl[u])):
                regs[("AGE", self.win_age(X, r))] = age(b, 1, self.nb, 0, 0)
                regs[("STR", self.win_age(X, r))] = strides(s0, s1, 0, SLOT * sx)
                regs[("AGE", self.win_age(Y, r))] = age(b, 0, self.nb, 0, 6)
                regs[("STR", self.win_age(Y, r))] = strides(s0, s1, 0, SLOT * sy)
            self.red_pes(regs, u, self.mem(X))
        regs[("OUT",)] = self.out_sel(3)
        return regs

    def k_scl(self, X, sx, Y, sy):
        U = self.U
        regs = self.base_regs()
        regs[("FLB",)] = (N // U - 1) | (IV3 << 24)
        for u in range(U):
            r0, r1 = 2 * u, 2 * u + 1
            regs[("AGE", self.win_age(X, r1))] = age(u, 1, self.nb, 0, 0)
            regs[("STR", self.win_age(X, r1))] = strides(U, 0, 0, SLOT * sx)
            regs[("AGE", self.win_age(Y, r0))] = age(u, 0, self.nb, 0, 7)
            regs[("STR", self.win_age(Y, r0))] = strides(U, 0, 0, SLOT * sy)
            self.fwd_pes(regs, u, self.mem(X), a_const=True, b_const=True)
        regs[("OUT",)] = self.out_sel(3)
        return regs


# --------------------------------------------------------------------------
# SpM layout (windows of 4 slots x 256 words; see the report, section 3)
# --------------------------------------------------------------------------
PING, PONG = 0, 1
SHAT_HOME = [(PING, 3), (PONG, 1), (PING, 1), (PONG, 2), (PING, 2)]
ACC_SLOT = 0              # acc lives in slot 0 of both windows (opposite parity to s_hat)
INV_SCRATCH = 3           # Pong slot 3: INTT partner of Ping slot 0, and final output
NTT_SCRATCH = {PING: (PONG, 3), PONG: (PING, 0)}


def chain_kernels(cfg):
    """List of (group, label, regs, checkpoint) in execution order.
    checkpoint = (window, slot, golden key, index) to verify in the debug build."""
    ks = []
    # once per s: forward NTT of each s_j in its home slot
    for j, (w, s) in enumerate(SHAT_HOME):
        sw, ss = NTT_SCRATCH[w]
        for st in range(8):
            src, dst = ((w, s), (sw, ss)) if st % 2 == 0 else ((sw, ss), (w, s))
            ks.append(("S", f"FWD s{j} L{st}", cfg.k_fwd(st, src[0], src[1], dst[0], dst[1]),
                       ("shat", j, w, s) if st == 7 else None))
    # per output polynomial
    for j, (w, s) in enumerate(SHAT_HOME):
        # XOR bank map: bank parity includes popcount(slot); s_hat and acc must differ in it
        assert bin(s).count('1') % 2 != bin(ACC_SLOT).count('1') % 2 or j == 0
        Y = 1 - w
        ks.append(("PWA", f"PWA j{j}", cfg.k_pwa(w, None if j == 0 else ACC_SLOT, s, Y, ACC_SLOT),
                   ("acc", j, Y, ACC_SLOT)))
    acc_w = 1 - SHAT_HOME[-1][0]                                  # Pong
    ks.append(("RED", "RED", cfg.k_red(acc_w, ACC_SLOT, 1 - acc_w, ACC_SLOT), ("red", 0, 1 - acc_w, ACC_SLOT)))
    cur = (1 - acc_w, ACC_SLOT)                                   # Ping slot 0
    other = (acc_w, INV_SCRATCH)                                  # Pong slot 3
    for layer in range(8):
        ks.append(("INV", f"INV L{layer}", cfg.k_inv(layer, cur[0], cur[1], other[0], other[1]),
                   ("inv", layer, other[0], other[1])))
        cur, other = other, cur
    ks.append(("SCL", "SCL", cfg.k_scl(cur[0], cur[1], other[0], other[1]), ("inv", 8, other[0], other[1])))
    return ks, other


# --------------------------------------------------------------------------
# C emission
# --------------------------------------------------------------------------
def carr(name, vals, per=8, ctype="int32_t"):
    lines = [f"static const {ctype} {name}[{len(vals)}] = {{"]
    for i in range(0, len(vals), per):
        lines.append("  " + ", ".join(str(v) for v in vals[i:i + per]) + ",")
    lines.append("};")
    return "\n".join(lines)


def carr2(name, rows):
    lines = [f"static const int32_t {name}[{len(rows)}][N] = {{"]
    for r in rows:
        lines.append("  {")
        for i in range(0, N, 8):
            lines.append("    " + ", ".join(str(v) for v in r[i:i + 8]) + ",")
        lines.append("  },")
    lines.append("};")
    return "\n".join(lines)


GROUPS = ["S", "PWA", "RED", "INV", "SCL"]

# report layout (uint32 words)
R_FIELDS = ["magic", "U", "hw_errs", "sw_errs", "first_bad_idx", "first_bad_hw",
            "t_tw_preload", "t_cfg_static",
            "t_s_write", "t_s_cfg", "t_s_run",
            "t_a_write", "t_pwa_cfg", "t_pwa_run", "t_red_cfg", "t_red_run",
            "t_inv_cfg", "t_inv_run", "t_scl_cfg", "t_scl_run", "t_read",
            "n_kernels_s", "n_kernels_r", "n_writes_s", "n_writes_r",
            "sw_s", "sw_r", "sw_ref64_r", "dbg_fail_mask", "dbg_first_cp", "dbg_errs", "done"]
MAGIC = 0xC4A1D000


def gen(U, debug, ii1=False):
    G = golden()
    cfg = Cfg(U, ii1)
    cfg.state[("GEN",)] = (1 << 18) | 1       # written by config_static()
    ks, final = chain_kernels(cfg)
    K = 4 * U                       # first raw bank of the twiddle stream
    ctrl_xor = (1 << 2) | {1: 1, 2: 2, 4: 3}[U]

    # gold intermediate checkpoints
    def gold_of(cp):
        key, idx = cp[0], cp[1]
        return {"shat": G["shat"], "acc": G["acc"], "red": [G["red"]], "inv": G["inv"]}[key][idx]

    cps = [k[3] for k in ks if k[3] is not None]
    body = []
    n_writes = {"S": 0, "R": 0}
    n_k = {"S": 0, "R": 0}
    cp_idx = 0
    first_r = True
    for grp, label, regs, cp in ks:
        writes = cfg.emit(regs)
        ph = "S" if grp == "S" else "R"
        n_writes[ph] += len(writes)
        n_k[ph] += 1
        if grp == "PWA":
            j = int(label.split("j")[1])
            if first_r:
                first_r = False
                body.append("  /* ======== per output polynomial ======== */")
            body.append(f"  /* A_{j} -> A slot of the twiddle stream (the previous kernel is DONE: R7) */")
            body.append("  t0 = rd_cycle();")
            body.append(f"  write_A({j});")
            body.append("  t_aw += rd_cycle() - t0;")
        g = grp.lower()
        body.append(f"  /* {label}: {len(writes)} control writes */")
        body.append("  t0 = rd_cycle();")
        body.extend(writes)
        body.append("  t1 = rd_cycle();")
        body.append("  MAGE_START();")
        body.append("  MAGE_WAIT_DONE();")
        body.append("  t2 = rd_cycle();")
        body.append(f"  c_{g} += t1 - t0; x_{g} += t2 - t1;")
        if debug and cp is not None:
            w, s = cp[2], cp[3]
            body.append(f"  dbg_check({cp_idx}, {w}, {s});")
            cp_idx += 1
        if grp == "S" and label.endswith("s4 L7"):
            body.append("  rep[R_t_s_cfg] = c_s; rep[R_t_s_run] = x_s;")

    nwin = 2 * U
    src = []
    src.append(f"""// Copyright 2026 Politecnico di Torino.
// Solderpad Hardware License, Version 2.1, see LICENSE.md for details.
// SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
//
// File: chain{U}u{'_ii1' if ii1 else ''}{'_dbg' if debug else ''}.c  (GENERATED by chain/make_chain.py - do not edit)
// Description: One output polynomial of A*s (ML-DSA-65, l = 5) chained inside the Mage
//              SpM with {U} computing unit(s): forward NTT of the five s_j (once per s),
//              then pointwise-accumulate, reduce32, inverse NTT and scaling, with no
//              CPU round-trip between kernels. Verified against a host-computed golden
//              ({'every intermediate checkpoint is read back and compared' if debug else 'final result only; the _dbg variant checks every intermediate'}).
//              See reports/chain-pipeline.md.

// MAGE_CFG_HJSON = ips/Mage-and-Rogue/config/dae/cfg_ntt_{U}u_3stream.hjson

#include <stdint.h>
#include "mage.h"
#include "mage_cva6.h"
#include "mage_regs.h"

#define N        256U
#define L_POLYS  {L_POLYS}U
#define N_UNITS  {U}U
#define Q_VAL    {Q}U
#define QINV_VAL {QINV}U
#define CHAIN_DEBUG {1 if debug else 0}

#define CW(off, val) (*(volatile uint32_t *)(MAGE_CTRL_BASE + (off)) = (val))
#define MAGE_START() do {{ asm volatile("fence rw, rw" ::: "memory"); REG_STATUS = (1U << MAGE_STATUS_START_BIT); }} while (0)
#define MAGE_WAIT_DONE() do {{ while (!((REG_STATUS >> MAGE_STATUS_DONE_BIT) & 1U)); asm volatile("fence rw, rw" ::: "memory"); }} while (0)

/* CPU view of the SpM (CPU XOR mode on): word offset = AGE flat address */
#define WIN_PING ((volatile uint32_t *)(MAGE_DATA_BASE))
#define WIN_PONG ((volatile uint32_t *)(MAGE_DATA_BASE + {nwin}U * BANK_SIZE_BYTES))
#define TW_STREAM ((volatile uint32_t *)(MAGE_DATA_BASE + {K}U * BANK_SIZE_BYTES))

static inline uint32_t rd_cycle(void) {{
  uint32_t c;
  asm volatile("csrr %0, mcycle" : "=r"(c) :: "memory");
  return c;
}}
""")
    src.append("enum {" + ", ".join(f"R_{f}" for f in R_FIELDS) + ", R_LEN };")
    src.append(f"#define REP_MAGIC 0x{MAGIC:08X}U")
    src.append("volatile uint32_t rep[R_LEN];")
    src.append(carr("zetas", ZETAS))
    src.append(carr("itw", itw_table()))
    src.append(carr2("s_in", G["s"]))
    src.append(carr2("a_row", G["A"]))
    src.append(carr("gold_t", G["t"]))
    if debug:
        src.append(f"#define N_CP {len(cps)}U")
        src.append(carr2("gold_cp", [gold_of(c) for c in cps]))
    src.append(r'''
static int32_t hw_t[N];
static int32_t sw_shat[L_POLYS][N];
static int32_t sw_t[N];

/* ---------------- 32-bit-only software baseline (same arithmetic) ---------------- */
#define MONT32(res, a, b) do {                                         \
    int32_t lo_, hi_, t_, th_;                                         \
    asm("mul  %0, %1, %2" : "=r"(lo_) : "r"(a), "r"(b));            \
    asm("mulh %0, %1, %2" : "=r"(hi_) : "r"(a), "r"(b));            \
    t_ = (int32_t)((uint32_t)lo_ * QINV_VAL);                          \
    asm("mulh %0, %1, %2" : "=r"(th_) : "r"(t_), "r"((int32_t)Q_VAL)); \
    (res) = hi_ - th_;                                                 \
  } while (0)

static void __attribute__((noinline)) ntt32(int32_t a[N]) {
  unsigned int len, start, j, k = 0;
  int32_t zeta, t;
  for (len = 128; len > 0; len >>= 1) {
    for (start = 0; start < N; start = j + len) {
      zeta = zetas[++k];
      for (j = start; j < start + len; ++j) {
        MONT32(t, zeta, a[j + len]);
        a[j + len] = a[j] - t;
        a[j] = a[j] + t;
      }
    }
  }
}

static void __attribute__((noinline)) invntt32(int32_t a[N]) {
  unsigned int start, len, j, k = 256;
  int32_t t, zeta;
  const int32_t f = 41978;
  for (len = 1; len < N; len <<= 1) {
    for (start = 0; start < N; start = j + len) {
      zeta = -zetas[--k];
      for (j = start; j < start + len; ++j) {
        t = a[j];
        a[j] = t + a[j + len];
        a[j + len] = t - a[j + len];
        MONT32(a[j + len], zeta, a[j + len]);
      }
    }
  }
  for (j = 0; j < N; ++j) MONT32(a[j], f, a[j]);
}

static void __attribute__((noinline)) pointwise_acc32(int32_t w[N], const int32_t u[][N], const int32_t v[][N]) {
  for (unsigned i = 0; i < N; i++) MONT32(w[i], u[0][i], v[0][i]);
  for (unsigned l = 1; l < L_POLYS; l++)
    for (unsigned i = 0; i < N; i++) { int32_t t; MONT32(t, u[l][i], v[l][i]); w[i] += t; }
}

static void __attribute__((noinline)) reduce32_poly(int32_t a[N]) {
  for (unsigned i = 0; i < N; i++) { int32_t t = (a[i] + (1 << 22)) >> 23; a[i] = a[i] - t * (int32_t)Q_VAL; }
}

/* reference montgomery_reduce(int64_t) variant of the per-row part, for the record */
static int32_t mont64(int64_t a) {
  int32_t t = (int64_t)(int32_t)a * (int64_t)QINV_VAL;
  return (int32_t)((a - (int64_t)t * (int64_t)Q_VAL) >> 32);
}
static void __attribute__((noinline)) row_ref64(int32_t w[N], const int32_t u[][N], const int32_t v[][N]) {
  unsigned start, len, j, k = 256;
  for (unsigned i = 0; i < N; i++) w[i] = mont64((int64_t)u[0][i] * v[0][i]);
  for (unsigned l = 1; l < L_POLYS; l++)
    for (unsigned i = 0; i < N; i++) w[i] += mont64((int64_t)u[l][i] * v[l][i]);
  for (unsigned i = 0; i < N; i++) { int32_t t = (w[i] + (1 << 22)) >> 23; w[i] = w[i] - t * (int32_t)Q_VAL; }
  for (len = 1; len < N; len <<= 1)
    for (start = 0; start < N; start = j + len) {
      int32_t zeta = -zetas[--k];
      for (j = start; j < start + len; ++j) {
        int32_t t = w[j];
        w[j] = t + w[j + len];
        w[j + len] = t - w[j + len];
        w[j + len] = mont64((int64_t)zeta * w[j + len]);
      }
    }
  for (j = 0; j < N; ++j) w[j] = mont64((int64_t)41978 * w[j]);
}

/* ---------------- SpM data movement ---------------- */
/* Writes: plain loop (measured: unrolled and memcpy are no faster, spm_copy). */
static void __attribute__((noinline)) spm_write(volatile uint32_t *dst, const int32_t *v) {
  for (uint32_t i = 0; i < N; i++) dst[i] = (uint32_t)v[i];
}
/* Reads: 8 volatile loads, then 8 stores (measured ~11.5 vs ~16.1 cycles/word for the loop). */
static void __attribute__((noinline)) spm_read(volatile uint32_t *spm, int32_t *v) {
  for (uint32_t b = 0; b < N; b += 8) {
    uint32_t t0 = spm[b + 0], t1 = spm[b + 1], t2 = spm[b + 2], t3 = spm[b + 3];
    uint32_t t4 = spm[b + 4], t5 = spm[b + 5], t6 = spm[b + 6], t7 = spm[b + 7];
    v[b + 0] = (int32_t)t0; v[b + 1] = (int32_t)t1; v[b + 2] = (int32_t)t2; v[b + 3] = (int32_t)t3;
    v[b + 4] = (int32_t)t4; v[b + 5] = (int32_t)t5; v[b + 6] = (int32_t)t6; v[b + 7] = (int32_t)t7;
  }
}
''')
    src.append("static volatile uint32_t *win(uint32_t w) { return w ? WIN_PONG : WIN_PING; }")
    src.append("static void write_s(void) {")
    for j, (w, s) in enumerate(SHAT_HOME):
        src.append(f"  spm_write(win({w}) + {256 * s}U, s_in[{j}]);")
    src.append('  asm volatile("fence w, w" ::: "memory");\n}')
    src.append("/* A_j -> twiddle stream rows 512..767; the CPU interleaved map puts A[U*r + u] in")
    src.append("   twiddle bank u, row 512 + r: the order in which CU u consumes it. */")
    src.append("static void write_A(uint32_t j) {")
    src.append(f"  spm_write(TW_STREAM + {512 * U}U, a_row[j]);")
    src.append('  asm volatile("fence w, w" ::: "memory");\n}')
    src.append(f"""
static void preload_twiddles(void) {{
  /* linear map (REG_BLOCK_SIZE = 0): zetas at rows 0..255, inverse table at 256..511 of every twiddle bank */
  for (uint32_t u = 0; u < N_UNITS; u++) {{
    volatile uint32_t *b = MAGE_BANK({K}U + u);
    for (uint32_t i = 0; i < N; i++) {{ b[i] = (uint32_t)zetas[i]; b[256U + i] = (uint32_t)itw[i]; }}
  }}
  asm volatile("fence w, w" ::: "memory");
}}

static void config_static(void) {{
  REG_GEN_CFG = (1U << 18) | 1U;
  REG_BLOCK_SIZE = 0x{ctrl_xor:08X}U;
  REG_STREAM_XOR_MODE = (1U << 1) | (1U << 0);
  REG_ILB_HWL = 0x{IV3 << 24:08X}U;
  REG_INC_HWL = 0x01010101U;
  for (uint32_t i = 0; i < {5 * U}U; i++) REG_STRIDE_MODE(i) = 0U;
{cfg_static_acc(U)}
{cfg_static_sel(U)}
  asm volatile("fence w, w" ::: "memory");
}}
""")
    if debug:
        src.append(r'''
static uint32_t dbg_fail_mask, dbg_first_cp = 0xFFFFFFFFU, dbg_errs;
static void dbg_check(uint32_t cp, uint32_t w, uint32_t slot) {
  static int32_t buf[N];
  spm_read(win(w) + 256U * slot, buf);
  uint32_t e = 0;
  for (uint32_t i = 0; i < N; i++) if (buf[i] != gold_cp[cp][i]) e++;
  if (e) { if (cp < 32U) dbg_fail_mask |= 1U << cp; if (dbg_first_cp == 0xFFFFFFFFU) dbg_first_cp = cp; dbg_errs += e; }
}
''')
    src.append("int main(void) {")
    src.append("  uint32_t t0, t1, t2, t_aw = 0U;")
    src.append("  uint32_t " + ", ".join(f"c_{g.lower()} = 0U, x_{g.lower()} = 0U" for g in GROUPS) + ";")
    src.append(f"""  rep[R_magic] = REP_MAGIC;
  rep[R_U] = N_UNITS;

  /* software baseline, same binary, -O2, 32-bit only */
  for (uint32_t j = 0; j < L_POLYS; j++) for (uint32_t i = 0; i < N; i++) sw_shat[j][i] = s_in[j][i];
  t0 = rd_cycle();
  for (uint32_t j = 0; j < L_POLYS; j++) ntt32(sw_shat[j]);
  rep[R_sw_s] = rd_cycle() - t0;
  t0 = rd_cycle();
  pointwise_acc32(sw_t, a_row, sw_shat);
  reduce32_poly(sw_t);
  invntt32(sw_t);
  rep[R_sw_r] = rd_cycle() - t0;
  {{
    static int32_t w64[N];
    t0 = rd_cycle();
    row_ref64(w64, a_row, (const int32_t (*)[N])sw_shat);
    rep[R_sw_ref64_r] = rd_cycle() - t0;
    uint32_t e = 0;
    for (uint32_t i = 0; i < N; i++) {{ if (sw_t[i] != gold_t[i]) e++; if (w64[i] != gold_t[i]) e++; }}
    rep[R_sw_errs] = e;
  }}

  /* one-off: twiddle tables (outside T_total, like the NTT benchmarks) */
  REG_BLOCK_SIZE = 0U;
  t0 = rd_cycle();
  preload_twiddles();
  rep[R_t_tw_preload] = rd_cycle() - t0;
  t0 = rd_cycle();
  config_static();
  rep[R_t_cfg_static] = rd_cycle() - t0;

  /* ======== once per s: write the five s_j, forward NTT in place ======== */
  t0 = rd_cycle();
  write_s();
  rep[R_t_s_write] = rd_cycle() - t0;
""")
    src.extend(body)
    src.append(f"""
  /* ======== read the result ======== */
  t0 = rd_cycle();
  spm_read(win({final[0]}) + {256 * final[1]}U, hw_t);
  asm volatile("fence r, r" ::: "memory");
  rep[R_t_read] = rd_cycle() - t0;

  rep[R_t_a_write] = t_aw;
  rep[R_t_pwa_cfg] = c_pwa; rep[R_t_pwa_run] = x_pwa;
  rep[R_t_red_cfg] = c_red; rep[R_t_red_run] = x_red;
  rep[R_t_inv_cfg] = c_inv; rep[R_t_inv_run] = x_inv;
  rep[R_t_scl_cfg] = c_scl; rep[R_t_scl_run] = x_scl;
  rep[R_n_kernels_s] = {n_k['S']}U; rep[R_n_kernels_r] = {n_k['R']}U;
  rep[R_n_writes_s] = {n_writes['S']}U; rep[R_n_writes_r] = {n_writes['R']}U;

  uint32_t e = 0, first = 0xFFFFFFFFU;
  for (uint32_t i = 0; i < N; i++) if (hw_t[i] != gold_t[i]) {{ if (!e) first = i; e++; }}
  rep[R_hw_errs] = e;
  rep[R_first_bad_idx] = first;
  rep[R_first_bad_hw] = (first < N) ? (uint32_t)hw_t[first] : 0U;
""")
    if debug:
        src.append("  rep[R_dbg_fail_mask] = dbg_fail_mask; rep[R_dbg_first_cp] = dbg_first_cp; rep[R_dbg_errs] = dbg_errs;")
        src.append("  e += dbg_errs;")
    src.append("  rep[R_done] = REP_MAGIC;")
    src.append("  return (int)(e + rep[R_sw_errs]);\n}")
    text = "\n".join(src) + "\n"

    name = f"chain{U}u{'_ii1' if ii1 else ''}{'_dbg' if debug else ''}"
    d = MT / name
    d.mkdir(exist_ok=True)
    (d / f"{name}.c").write_text(text)
    return name, n_k, n_writes, len(cps)


def cfg_static_acc(U):
    n = {1: 1, 2: 2, 4: 3}[U]
    return "\n".join(f"  REG_ACC_HWLP_SEL_{i} = 0U;" for i in range(n)) if U != 1 else "  REG_ACC_HWLP_SEL_0 = 0U;"


def cfg_static_sel(U):
    width = 2 if U <= 2 else 3
    per = 2 * U
    val = 0
    for s in range(5 * U):
        rel = s % per if s < 4 * U else s - 4 * U
        val |= rel << (s * width)
    regs = []
    for k in range((5 * U * width + 31) // 32):
        v = (val >> (32 * k)) & 0xFFFFFFFF
        regs.append(f"  REG_LOAD_AGE_SEL({k}) = 0x{v:08X}U;\n  REG_PEA_DMEM_SEL({k}) = 0x{v:08X}U;")
    return "\n".join(regs)


def main():
    for U in (1, 2, 4):
        for ii1 in (False, True):
            for dbg in (False, True):
                name, nk, nw, ncp = gen(U, dbg, ii1)
                print(f"{name}: kernels S={nk['S']} R={nk['R']}, control writes S={nw['S']} R={nw['R']}, checkpoints={ncp}")


if __name__ == "__main__":
    main()
