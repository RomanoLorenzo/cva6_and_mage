// Copyright 2026 Politecnico di Torino.
// Solderpad Hardware License, Version 2.1, see LICENSE.md for details.
// SPDX-License-Identifier: Apache-2.0 WITH SHL-2.1
//
// File: shake_baseline.c
// Description: P0 baseline for the Keccak bridge work: software SHAKE on CVA6
//              (cv32a60x, rv32imc), timed with mcycle. No Mage accelerator
//              access at all; this is CPU-only code.
//
// Provenance: the Keccak-f[1600] permutation and the sponge (absorb_once /
//   squeezeblocks, padding 0x1F ... 0x80) follow the structure of the public
//   domain implementations of Kyber/Dilithium's fips202.c (Ronny Van Keer,
//   TweetFips202 by Van Assche, Bernstein, Schwabe, which is also the basis of
//   tiny_sha3 for the rho/pi chain and its constants). The code below is a
//   fresh, compact implementation written for this test; it is not copied from
//   a file in this repository. The rejection samplers follow FIPS 203
//   SampleNTT and FIPS 204 RejNTTPoly (Kyber/Dilithium reference rej_uniform).
//
// Permutation implementations (both timed, same algorithmic structure):
//   keccakf32 : 32-bit-only. Each 64-bit lane is two plain uint32_t halves
//               (lo = s[2k], hi = s[2k+1]; no bit-interleaving). The state in
//               memory is byte-identical to the standard little-endian state,
//               so absorb and squeeze are word XOR / word copy with no
//               conversion. It is the implementation used in the SHAKE and
//               sampling measurements. Note: cva6.py builds cv32a60x tests with
//               -march=rv32imc_zba_zbb_zbs_zbc (RVB=1 in the core config), so
//               GCC may use andn (chi) from Zbb. A 64-bit rotate on plain
//               halves still costs ~6 ops (no funnel shift); bit-interleaving
//               would make it 2 rori, at the price of converting every
//               absorbed and squeezed word. That variant was NOT implemented,
//               so this permutation is a reasonable but not a minimum-cost
//               32-bit baseline (see reports/shake-baseline-plan.md).
//   keccakf64 : uint64_t lanes (what the Kyber/Dilithium reference uses).
//               Timed on the permutation only, to show what the 64-bit type
//               costs on this core (the NTT's int64_t had the same issue).
//
// Intervals (all mcycle deltas of CVA6; "T_total" convention of the NTT tests
// does not apply because no accelerator is involved; every window here is the
// complete CPU cost of the stated operation):
//   kf32_cold / kf64_cold   one permutation, first call after reset
//   kf32_warm_x8 / ..       8 chained permutations (divide by 8 for cycles/perm)
//   sNNN_total              absorb + squeeze, uninstrumented window
//   sNNN_absorb/_sq/_perm   from a separate instrumented run (see below)
//   mk_*/md_*               polynomial generation, summed over NPOLY seeds
//
// Instrumented run: the permutation wrapper accumulates its own mcycle delta
// (g_perm_cyc), which adds ~10 cycles per permutation to the wall-clock of that
// run. The *_total fields come from an uninstrumented run and are the figures
// to quote; the split fields come from the instrumented run, and
// "residual" = inst_total - (perm + non-perm absorb + squeeze copy + sample)
// is the loop/mcycle-read overhead.
//
// Reporting: results are written to the global array shake_report[]
// (field order = SHK_FIELDS below) and read back from the simulation trace by
// parse_shake_log.py, exactly like prof_report[] of the nttp tests.
//
// Build modes: the default (no define) is the bare-metal CVA6 test. With
// -DHOST the same source runs on the host (rd_cycle = 0), checks correctness
// only and prints the verdict; timing fields are meaningless there.

// MAGE_CFG_HJSON = ips/Mage-and-Rogue/config/dae/cfg_ntt_1u_3stream.hjson

#include <stdint.h>
#include <stdio.h>
#include <stdbool.h>

#ifndef HOST
#define DRAM_BASE             ((volatile uint32_t *)(0x80000000UL))
#endif

#include "shake_vectors.h"

typedef uint32_t __attribute__((may_alias, aligned(4))) u32a;

#define SHAKE128_RATE 168U
#define SHAKE256_RATE 136U
#define KEM_Q         3329U     // ML-KEM modulus (FIPS 203)
#define DSA_Q         8380417U  // ML-DSA / Dilithium modulus; the repo's NTT tests use this one
#define N_COEF        256U
#define MAX_BLOCKS    8U

/* ---- instrumentation -------------------------------------------------- */
#ifdef HOST
static inline uint32_t rd_cycle(void) { return 0U; }
static inline uint32_t rd_instret(void) { return 0U; }
#else
static inline uint32_t rd_cycle(void) {
  uint32_t c;
  asm volatile("csrr %0, mcycle" : "=r"(c));
  return c;
}
static inline uint32_t rd_instret(void) {
  uint32_t c;
  asm volatile("csrr %0, minstret" : "=r"(c));
  return c;
}
#endif

/* Report fields. Parsed by parse_shake_log.py between the two markers. */
/* FIELDS-BEGIN */
#define SHK_FIELDS(X) \
  X(magic) X(version) \
  X(errs_total) X(errs_kf) X(errs_s128) X(errs_s256) X(errs_mk) X(errs_md) \
  X(kf32_cold) X(kf32_warm_x8) X(kf32_warm_ins_x8) X(kf64_cold) X(kf64_warm_x8) \
  X(s128_cold) X(s128_total) X(s128_absorb) X(s128_sq) X(s128_perm) X(s128_nperm) \
  X(s256_cold) X(s256_total) X(s256_absorb) X(s256_sq) X(s256_perm) X(s256_nperm) \
  X(mk_npoly) X(mk_cold_poly0) X(mk_total) X(mk_p0) X(mk_p1) X(mk_p2) X(mk_p3) \
  X(mk_inst_total) X(mk_absorb) X(mk_absorb_perm) X(mk_sq) X(mk_sq_perm) \
  X(mk_samp) X(mk_blocks) X(mk_perms) \
  X(md_npoly) X(md_cold_poly0) X(md_total) X(md_p0) X(md_p1) X(md_p2) X(md_p3) \
  X(md_inst_total) X(md_absorb) X(md_absorb_perm) X(md_sq) X(md_sq_perm) \
  X(md_samp) X(md_blocks) X(md_perms) \
  X(sentinel)
/* FIELDS-END */

enum {
#define X(n) F_##n,
  SHK_FIELDS(X)
#undef X
  SHK_NFIELDS
};
#define SHK_MAGIC 0x53484B42U  /* 'SHKB' */

/* Read back from the simulation trace by parse_shake_log.py. */
volatile uint32_t shake_report[SHK_NFIELDS];
#define REP(n) shake_report[F_##n]

/* ---- Keccak-f[1600], round constants ---------------------------------- */
#define RCP(x) (uint32_t)((x) & 0xFFFFFFFFULL), (uint32_t)((x) >> 32)
static const uint32_t RC32[48] = {
  RCP(0x0000000000000001ULL), RCP(0x0000000000008082ULL), RCP(0x800000000000808aULL),
  RCP(0x8000000080008000ULL), RCP(0x000000000000808bULL), RCP(0x0000000080000001ULL),
  RCP(0x8000000080008081ULL), RCP(0x8000000000008009ULL), RCP(0x000000000000008aULL),
  RCP(0x0000000000000088ULL), RCP(0x0000000080008009ULL), RCP(0x000000008000000aULL),
  RCP(0x000000008000808bULL), RCP(0x800000000000008bULL), RCP(0x8000000000008089ULL),
  RCP(0x8000000000008003ULL), RCP(0x8000000000008002ULL), RCP(0x8000000000000080ULL),
  RCP(0x000000000000800aULL), RCP(0x800000008000000aULL), RCP(0x8000000080008081ULL),
  RCP(0x8000000000008080ULL), RCP(0x0000000080000001ULL), RCP(0x8000000080008008ULL)
};
static const uint64_t RC64[24] = {
  0x0000000000000001ULL, 0x0000000000008082ULL, 0x800000000000808aULL, 0x8000000080008000ULL,
  0x000000000000808bULL, 0x0000000080000001ULL, 0x8000000080008081ULL, 0x8000000000008009ULL,
  0x000000000000008aULL, 0x0000000000000088ULL, 0x0000000080008009ULL, 0x000000008000000aULL,
  0x000000008000808bULL, 0x800000000000008bULL, 0x8000000000008089ULL, 0x8000000000008003ULL,
  0x8000000000008002ULL, 0x8000000000000080ULL, 0x000000000000800aULL, 0x800000008000000aULL,
  0x8000000080008081ULL, 0x8000000000008080ULL, 0x0000000080000001ULL, 0x8000000080008008ULL
};

/* rho-pi chain (j = destination lane, n = rotation), from tiny_sha3. The
 * chain starts from lane 1. */
#define RHOPI(M) \
  M(10, 1) M( 7, 3) M(11, 6) M(17,10) M(18,15) M( 3,21) M( 5,28) M(16,36) \
  M( 8,45) M(21,55) M(24, 2) M( 4,14) M(15,27) M(23,41) M(19,56) M(13, 8) \
  M(12,25) M( 2,43) M(20,62) M(14,18) M(22,39) M( 9,61) M( 6,20) M( 1,44)
/* theta columns: i, i-1, i+1 */
#define COLS(M) M(0,4,1) M(1,0,2) M(2,1,3) M(3,2,4) M(4,3,0)
/* chi rows: first lane of each row */
#define ROWS(M) M(0) M(5) M(10) M(15) M(20)

/* ---- keccakf32: plain 2 x uint32_t lanes ------------------------------ */
#define SH(n) ((n) & 31)
#define ROLL(l, h, n) ((n) < 32 ? (((l) << SH(n)) | ((h) >> SH(32 - (n)))) \
                     : (n) == 32 ? (h) \
                     : (((h) << SH(n)) | ((l) >> SH(64 - (n)))))
#define ROLH(l, h, n) ((n) < 32 ? (((h) << SH(n)) | ((l) >> SH(32 - (n)))) \
                     : (n) == 32 ? (l) \
                     : (((l) << SH(n)) | ((h) >> SH(64 - (n)))))

static void keccakf32(uint32_t s[50]) {
  uint32_t bl[5], bh[5], tl, th, ul, uh, dl, dh;
  uint32_t a0l, a0h, a1l, a1h, a2l, a2h, a3l, a3h, a4l, a4h;
  uint32_t r;

  for (r = 0; r < 24U; r++) {
    /* theta */
#define COLSUM(i, im, ip) \
    bl[i] = s[2*(i)] ^ s[2*(i)+10] ^ s[2*(i)+20] ^ s[2*(i)+30] ^ s[2*(i)+40]; \
    bh[i] = s[2*(i)+1] ^ s[2*(i)+11] ^ s[2*(i)+21] ^ s[2*(i)+31] ^ s[2*(i)+41];
    COLS(COLSUM)
#undef COLSUM
#define COLAPP(i, im, ip) \
    dl = bl[im] ^ ROLL(bl[ip], bh[ip], 1); \
    dh = bh[im] ^ ROLH(bl[ip], bh[ip], 1); \
    s[2*(i)] ^= dl;      s[2*(i)+1] ^= dh; \
    s[2*(i)+10] ^= dl;   s[2*(i)+11] ^= dh; \
    s[2*(i)+20] ^= dl;   s[2*(i)+21] ^= dh; \
    s[2*(i)+30] ^= dl;   s[2*(i)+31] ^= dh; \
    s[2*(i)+40] ^= dl;   s[2*(i)+41] ^= dh;
    COLS(COLAPP)
#undef COLAPP
    /* rho + pi */
    tl = s[2]; th = s[3];
#define STEP(j, n) \
    ul = s[2*(j)]; uh = s[2*(j)+1]; \
    s[2*(j)]   = ROLL(tl, th, n); \
    s[2*(j)+1] = ROLH(tl, th, n); \
    tl = ul; th = uh;
    RHOPI(STEP)
#undef STEP
    /* chi */
#define CHIROW(b) \
    a0l = s[2*(b)];   a0h = s[2*(b)+1]; \
    a1l = s[2*(b)+2]; a1h = s[2*(b)+3]; \
    a2l = s[2*(b)+4]; a2h = s[2*(b)+5]; \
    a3l = s[2*(b)+6]; a3h = s[2*(b)+7]; \
    a4l = s[2*(b)+8]; a4h = s[2*(b)+9]; \
    s[2*(b)]   = a0l ^ (~a1l & a2l); s[2*(b)+1] = a0h ^ (~a1h & a2h); \
    s[2*(b)+2] = a1l ^ (~a2l & a3l); s[2*(b)+3] = a1h ^ (~a2h & a3h); \
    s[2*(b)+4] = a2l ^ (~a3l & a4l); s[2*(b)+5] = a2h ^ (~a3h & a4h); \
    s[2*(b)+6] = a3l ^ (~a4l & a0l); s[2*(b)+7] = a3h ^ (~a4h & a0h); \
    s[2*(b)+8] = a4l ^ (~a0l & a1l); s[2*(b)+9] = a4h ^ (~a0h & a1h);
    ROWS(CHIROW)
#undef CHIROW
    /* iota */
    s[0] ^= RC32[2*r];
    s[1] ^= RC32[2*r+1];
  }
}

/* ---- keccakf64: uint64_t lanes (reference style), same structure ------- */
#define ROL64(x, n) (((x) << (n)) | ((x) >> (64 - (n))))

static void keccakf64(uint64_t s[25]) {
  uint64_t b[5], t, u, a0, a1, a2, a3, a4;
  uint32_t r;

  for (r = 0; r < 24U; r++) {
#define COLSUM(i, im, ip) b[i] = s[i] ^ s[(i)+5] ^ s[(i)+10] ^ s[(i)+15] ^ s[(i)+20];
    COLS(COLSUM)
#undef COLSUM
#define COLAPP(i, im, ip) \
    t = b[im] ^ ROL64(b[ip], 1); \
    s[i] ^= t; s[(i)+5] ^= t; s[(i)+10] ^= t; s[(i)+15] ^= t; s[(i)+20] ^= t;
    COLS(COLAPP)
#undef COLAPP
    t = s[1];
#define STEP(j, n) u = s[j]; s[j] = ROL64(t, n); t = u;
    RHOPI(STEP)
#undef STEP
#define CHIROW(c) \
    a0 = s[c]; a1 = s[(c)+1]; a2 = s[(c)+2]; a3 = s[(c)+3]; a4 = s[(c)+4]; \
    s[c]     = a0 ^ (~a1 & a2); \
    s[(c)+1] = a1 ^ (~a2 & a3); \
    s[(c)+2] = a2 ^ (~a3 & a4); \
    s[(c)+3] = a3 ^ (~a4 & a0); \
    s[(c)+4] = a4 ^ (~a0 & a1);
    ROWS(CHIROW)
#undef CHIROW
    s[0] ^= RC64[r];
  }
}

/* ---- sponge (uses keccakf32) ------------------------------------------ */
typedef struct { uint32_t s[50]; } kstate;

static uint32_t g_inst, g_perm_cyc, g_perm_cnt;

static void permute(kstate *st) {
  if (g_inst) {
    uint32_t t0 = rd_cycle();
    keccakf32(st->s);
    g_perm_cyc += rd_cycle() - t0;
  } else {
    keccakf32(st->s);
  }
  g_perm_cnt++;
}

/* msg must be 4-byte aligned (callers use aligned arrays). */
static void shake_absorb_once(kstate *st, uint32_t rate, const uint8_t *msg, uint32_t len) {
  uint32_t i;
  uint8_t *sb = (uint8_t *)st->s;
  for (i = 0; i < 50U; i++) st->s[i] = 0U;
  while (len >= rate) {
    for (i = 0; i < rate / 4U; i++) st->s[i] ^= ((const u32a *)msg)[i];
    permute(st);
    msg += rate;
    len -= rate;
  }
  for (i = 0; i < len; i++) sb[i] ^= msg[i];
  sb[len] ^= 0x1FU;
  sb[rate - 1U] ^= 0x80U;
}

/* out must be 4-byte aligned. */
static void shake_squeezeblocks(uint8_t *out, uint32_t nblocks, uint32_t rate, kstate *st) {
  uint32_t i;
  while (nblocks--) {
    permute(st);
    for (i = 0; i < rate / 4U; i++) ((u32a *)out)[i] = st->s[i];
    out += rate;
  }
}

/* ---- rejection samplers ------------------------------------------------ */
static uint32_t rej_kem(uint32_t *c, uint32_t ctr, const uint8_t *buf, uint32_t buflen) {
  uint32_t pos = 0, d1, d2;
  while (ctr < N_COEF && pos + 3U <= buflen) {
    d1 = (buf[pos] | ((uint32_t)buf[pos + 1] << 8)) & 0xFFFU;
    d2 = ((buf[pos + 1] >> 4) | ((uint32_t)buf[pos + 2] << 4)) & 0xFFFU;
    pos += 3U;
    if (d1 < KEM_Q) c[ctr++] = d1;
    if (ctr < N_COEF && d2 < KEM_Q) c[ctr++] = d2;
  }
  return ctr;
}

static uint32_t rej_dsa(uint32_t *c, uint32_t ctr, const uint8_t *buf, uint32_t buflen) {
  uint32_t pos = 0, t;
  while (ctr < N_COEF && pos + 3U <= buflen) {
    t  = buf[pos];
    t |= (uint32_t)buf[pos + 1] << 8;
    t |= (uint32_t)buf[pos + 2] << 16;
    t &= 0x7FFFFFU;
    pos += 3U;
    if (t < DSA_Q) c[ctr++] = t;
  }
  return ctr;
}

/* ---- buffers and helpers ----------------------------------------------- */
static uint8_t out_buf[SHAKE128_RATE * MAX_BLOCKS] __attribute__((aligned(4)));
static uint32_t coef[N_COEF];
static uint32_t ks[50] __attribute__((aligned(8)));
static uint64_t ks64[25];

typedef struct {
  uint32_t absorb, absorb_perm, sq, sq_perm, samp, blocks, perms;
} acc_t;

static uint32_t cmp_bytes(const uint8_t *a, const uint8_t *b, uint32_t n) {
  uint32_t i, e = 0;
  for (i = 0; i < n; i++) e += (a[i] != b[i]);
  return e;
}
static uint32_t cmp_words(const uint32_t *a, const uint32_t *b, uint32_t n) {
  uint32_t i, e = 0;
  for (i = 0; i < n; i++) e += (a[i] != b[i]);
  return e;
}

/* One polynomial: SHAKE128 over a 34-byte seed, then squeeze init_blocks and
 * refill one block at a time until 256 coefficients are accepted. */
static uint32_t gen_poly(bool dsa, const uint8_t *seed, uint32_t init_blocks,
                         uint32_t *c, acc_t *acc, bool inst) {
  kstate st;
  uint32_t t0 = 0, nb = init_blocks, ctr = 0;

  g_inst = inst;
  g_perm_cnt = 0;
  if (inst) { g_perm_cyc = 0; t0 = rd_cycle(); }
  shake_absorb_once(&st, SHAKE128_RATE, seed, 34U);
  if (inst) { acc->absorb += rd_cycle() - t0; acc->absorb_perm += g_perm_cyc; }
  for (;;) {
    if (inst) { g_perm_cyc = 0; t0 = rd_cycle(); }
    shake_squeezeblocks(out_buf, nb, SHAKE128_RATE, &st);
    if (inst) { acc->sq += rd_cycle() - t0; acc->sq_perm += g_perm_cyc; t0 = rd_cycle(); }
    ctr = dsa ? rej_dsa(c, ctr, out_buf, nb * SHAKE128_RATE)
              : rej_kem(c, ctr, out_buf, nb * SHAKE128_RATE);
    if (inst) acc->samp += rd_cycle() - t0;
    acc->blocks += nb;
    if (ctr >= N_COEF) break;
    nb = 1U;
  }
  acc->perms += g_perm_cnt;
  g_inst = 0;
  return ctr;
}

/* cold: each polynomial once, first one reported separately (cold caches);
 * warm: same seeds again, uninstrumented, per-polynomial cycles;
 * inst: same seeds again, instrumented split. Returns mismatches. */
static uint32_t run_poly_case(bool dsa, const uint8_t *seeds, const uint32_t *gold,
                              const uint8_t *blocks, uint32_t npoly,
                              uint32_t *cold0, uint32_t *warm, uint32_t *tot,
                              uint32_t *inst_total, acc_t *acc) {
  uint32_t p, t0, t1, errs = 0, ctr;
  acc_t dummy = {0, 0, 0, 0, 0, 0, 0};

  for (p = 0; p < npoly; p++) {            /* cold pass (first poly is truly cold) */
    t0 = rd_cycle();
    ctr = gen_poly(dsa, seeds + 34U * p, dsa ? 5U : 3U, coef, &dummy, false);
    t1 = rd_cycle();
    if (p == 0) *cold0 = t1 - t0;
    errs += (ctr != N_COEF) + cmp_words(coef, gold + N_COEF * p, N_COEF);
  }
  *tot = 0;
  for (p = 0; p < npoly; p++) {            /* warm pass, uninstrumented */
    t0 = rd_cycle();
    ctr = gen_poly(dsa, seeds + 34U * p, dsa ? 5U : 3U, coef, &dummy, false);
    t1 = rd_cycle();
    warm[p] = t1 - t0;
    *tot += t1 - t0;
    errs += (ctr != N_COEF) + cmp_words(coef, gold + N_COEF * p, N_COEF);
  }
  *inst_total = 0;
  for (p = 0; p < npoly; p++) {            /* instrumented pass */
    t0 = rd_cycle();
    ctr = gen_poly(dsa, seeds + 34U * p, dsa ? 5U : 3U, coef, acc, true);
    t1 = rd_cycle();
    *inst_total += t1 - t0;
    errs += (ctr != N_COEF) + cmp_words(coef, gold + N_COEF * p, N_COEF);
  }
  /* The number of blocks the vectors say are needed must match what ran. */
  {
    uint32_t exp_blocks = 0;
    for (p = 0; p < npoly; p++) exp_blocks += blocks[p];
    errs += (acc->blocks != exp_blocks);
  }
  return errs;
}

/* A plain SHAKE call: absorb msg, squeeze nblocks. */
static void shake_call(uint32_t rate, const uint8_t *msg, uint32_t mlen, uint32_t nblocks,
                       uint32_t *absorb_cyc, uint32_t *sq_cyc, uint32_t *perm_cyc,
                       uint32_t *nperm, bool inst) {
  kstate st;
  uint32_t t0 = 0, t1 = 0;
  g_inst = inst;
  g_perm_cyc = 0;
  g_perm_cnt = 0;
  if (inst) t0 = rd_cycle();
  shake_absorb_once(&st, rate, msg, mlen);
  if (inst) { t1 = rd_cycle(); *absorb_cyc = t1 - t0; }
  shake_squeezeblocks(out_buf, nblocks, rate, &st);
  if (inst) { *sq_cyc = rd_cycle() - t1; *perm_cyc = g_perm_cyc; }
  *nperm = g_perm_cnt;
  g_inst = 0;
}

int main(void) {
  uint32_t t0, t1, i, errs_kf = 0, errs_s128 = 0, errs_s256 = 0, errs_mk = 0, errs_md = 0;
  uint32_t a, s, p, np, n, w[4];
  acc_t acc;

  /* ---- 1. Keccak-f[1600] alone: 1 cold + 8 warm chained permutations ---- */
  for (i = 0; i < 200U; i++) ((uint8_t *)ks)[i] = kf_init[i];
  t0 = rd_cycle();
  keccakf32(ks);
  REP(kf32_cold) = rd_cycle() - t0;
  a = rd_instret();
  t0 = rd_cycle();
  for (i = 0; i < 8U; i++) keccakf32(ks);
  t1 = rd_cycle();
  REP(kf32_warm_x8) = t1 - t0;
  REP(kf32_warm_ins_x8) = rd_instret() - a - 1U;   /* excludes the closing csrr */
  errs_kf += cmp_bytes((const uint8_t *)ks, kf_gold9, 200U);

  for (i = 0; i < 200U; i++) ((uint8_t *)ks64)[i] = kf_init[i];
  t0 = rd_cycle();
  keccakf64(ks64);
  REP(kf64_cold) = rd_cycle() - t0;
  t0 = rd_cycle();
  for (i = 0; i < 8U; i++) keccakf64(ks64);
  t1 = rd_cycle();
  REP(kf64_warm_x8) = t1 - t0;
  errs_kf += cmp_bytes((const uint8_t *)ks64, kf_gold9, 200U);

  /* ---- 2. SHAKE128 (34 B in, 3 blocks = 504 B = 126 words out) ---------- */
  t0 = rd_cycle();
  shake_call(SHAKE128_RATE, s128_msg, 34U, 3U, &a, &s, &p, &np, false);
  REP(s128_cold) = rd_cycle() - t0;
  errs_s128 += cmp_bytes(out_buf, s128_gold, 504U);
  t0 = rd_cycle();
  shake_call(SHAKE128_RATE, s128_msg, 34U, 3U, &a, &s, &p, &np, false);
  REP(s128_total) = rd_cycle() - t0;
  errs_s128 += cmp_bytes(out_buf, s128_gold, 504U);
  shake_call(SHAKE128_RATE, s128_msg, 34U, 3U, &a, &s, &p, &np, true);
  errs_s128 += cmp_bytes(out_buf, s128_gold, 504U);
  REP(s128_absorb) = a; REP(s128_sq) = s; REP(s128_perm) = p; REP(s128_nperm) = np;

  /* ---- 3. SHAKE256 (272 B = 2 rate blocks in, 1 block = 136 B out) ------- */
  t0 = rd_cycle();
  shake_call(SHAKE256_RATE, s256_msg, 272U, 1U, &a, &s, &p, &np, false);
  REP(s256_cold) = rd_cycle() - t0;
  errs_s256 += cmp_bytes(out_buf, s256_gold, 136U);
  t0 = rd_cycle();
  shake_call(SHAKE256_RATE, s256_msg, 272U, 1U, &a, &s, &p, &np, false);
  REP(s256_total) = rd_cycle() - t0;
  errs_s256 += cmp_bytes(out_buf, s256_gold, 136U);
  shake_call(SHAKE256_RATE, s256_msg, 272U, 1U, &a, &s, &p, &np, true);
  errs_s256 += cmp_bytes(out_buf, s256_gold, 136U);
  REP(s256_absorb) = a; REP(s256_sq) = s; REP(s256_perm) = p; REP(s256_nperm) = np;

  /* ---- 4. ML-KEM-style polynomial (q = 3329) ----------------------------- */
  acc = (acc_t){0, 0, 0, 0, 0, 0, 0};
  n = MK_NPOLY;
  errs_mk = run_poly_case(false, mk_seed, mk_gold, mk_blocks, n,
                          &a, w, &s, &t1, &acc);
  REP(mk_npoly) = n; REP(mk_cold_poly0) = a; REP(mk_total) = s;
  REP(mk_p0) = w[0]; REP(mk_p1) = w[1]; REP(mk_p2) = w[2]; REP(mk_p3) = w[3];
  REP(mk_inst_total) = t1; REP(mk_absorb) = acc.absorb; REP(mk_absorb_perm) = acc.absorb_perm;
  REP(mk_sq) = acc.sq; REP(mk_sq_perm) = acc.sq_perm; REP(mk_samp) = acc.samp;
  REP(mk_blocks) = acc.blocks; REP(mk_perms) = acc.perms;

  /* ---- 5. ML-DSA-style polynomial (q = 8380417) --------------------------- */
  acc = (acc_t){0, 0, 0, 0, 0, 0, 0};
  n = MD_NPOLY;
  errs_md = run_poly_case(true, md_seed, md_gold, md_blocks, n,
                          &a, w, &s, &t1, &acc);
  REP(md_npoly) = n; REP(md_cold_poly0) = a; REP(md_total) = s;
  REP(md_p0) = w[0]; REP(md_p1) = w[1]; REP(md_p2) = w[2]; REP(md_p3) = w[3];
  REP(md_inst_total) = t1; REP(md_absorb) = acc.absorb; REP(md_absorb_perm) = acc.absorb_perm;
  REP(md_sq) = acc.sq; REP(md_sq_perm) = acc.sq_perm; REP(md_samp) = acc.samp;
  REP(md_blocks) = acc.blocks; REP(md_perms) = acc.perms;

  /* ---- report ------------------------------------------------------------ */
  n = errs_kf + errs_s128 + errs_s256 + errs_mk + errs_md;
  REP(magic) = SHK_MAGIC;
  REP(version) = 1U;
  REP(errs_total) = n;
  REP(errs_kf) = errs_kf; REP(errs_s128) = errs_s128; REP(errs_s256) = errs_s256;
  REP(errs_mk) = errs_mk; REP(errs_md) = errs_md;
  REP(sentinel) = 0x5A5A5A5AU;

#ifdef HOST
  printf("shake_baseline HOST check: kf=%u s128=%u s256=%u mk=%u md=%u total=%u mismatches\n",
         errs_kf, errs_s128, errs_s256, errs_mk, errs_md, n);
  printf("mk blocks=%u perms=%u md blocks=%u perms=%u s128 nperm=%u s256 nperm=%u\n",
         REP(mk_blocks), REP(mk_perms), REP(md_blocks), REP(md_perms),
         REP(s128_nperm), REP(s256_nperm));
  printf("%s\n", n == 0 ? "Test Successful (host)" : "Test FAILED (host)");
#else
  DRAM_BASE[0] = (n == 0) ? 0xCAFE0000U : 0xDEADBEEFU;
  DRAM_BASE[1] = n;
#endif
  return (int)n;
}
