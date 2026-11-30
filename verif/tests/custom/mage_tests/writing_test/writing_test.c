// MAGE_CFG_HJSON = ips/Mage-and-Rogue/config/dae/cfg_2x2_2x2_full.hjson

#include <stdint.h>
#include <string.h>

#define DRAM_BASE ((volatile uint32_t *)(0x80000000UL)) // DRAM base address
#define N 16

#ifndef CLK
#define CLK 0
#endif

volatile int32_t *memcpy32 (int32_t *dest, const int32_t *src, size_t len);

volatile uint32_t vec[N] = {
  0x00000000, 0x11111111, 0x22222222, 0x33333333, 
  0x44444444, 0x55555555, 0x66666666, 0x77777777,
  0x88888888, 0x99999999, 0xaaaaaaaa, 0xbbbbbbbb,
  0xcccccccc, 0xdddddddd, 0xeeeeeeee, 0xffffffff
};

int main () {

#if CLK == 32
  for (int i = 0 ; i < N ; i++){
    DRAM_BASE[i] = vec[i];
  }
#elif CLK == 11
  DRAM_BASE[0] = vec[0];
  DRAM_BASE[1] = vec[1];
  DRAM_BASE[2] = vec[2];
  DRAM_BASE[3] = vec[3];
  DRAM_BASE[4] = vec[4];
  DRAM_BASE[5] = vec[5];
  DRAM_BASE[6] = vec[6];
  DRAM_BASE[7] = vec[7];
  DRAM_BASE[8] = vec[8];
  DRAM_BASE[9] = vec[9];
  DRAM_BASE[10] = vec[10];
  DRAM_BASE[11] = vec[11];
  DRAM_BASE[12] = vec[12];
  DRAM_BASE[13] = vec[13];
  DRAM_BASE[14] = vec[14];
  DRAM_BASE[15] = vec[15];
#elif CLK == 9
  *((volatile uint32_t *)(0x80000000UL)) = 0x00000000;
  *((volatile uint32_t *)(0x80000004UL)) = 0x11111111;
  *((volatile uint32_t *)(0x80000008UL)) = 0x22222222;
  *((volatile uint32_t *)(0x8000000CUL)) = 0x33333333;
  *((volatile uint32_t *)(0x80000010UL)) = 0x44444444;
  *((volatile uint32_t *)(0x80000014UL)) = 0x55555555;
  *((volatile uint32_t *)(0x80000018UL)) = 0x66666666;
  *((volatile uint32_t *)(0x8000001CUL)) = 0x77777777;
  *((volatile uint32_t *)(0x80000020UL)) = 0x88888888;
  *((volatile uint32_t *)(0x80000024UL)) = 0x99999999;
  *((volatile uint32_t *)(0x80000028UL)) = 0xaaaaaaaa;
  *((volatile uint32_t *)(0x8000002CUL)) = 0xbbbbbbbb;
  *((volatile uint32_t *)(0x80000030UL)) = 0xcccccccc;
  *((volatile uint32_t *)(0x80000034UL)) = 0xdddddddd;
  *((volatile uint32_t *)(0x80000038UL)) = 0xeeeeeeee;
  *((volatile uint32_t *)(0x8000003CUL)) = 0xffffffff;
#elif CLK == 24
  memcpy(DRAM_BASE, vec, N * sizeof(vec));
#elif CLK == 0
  memcpy32(DRAM_BASE, vec, N);
#else

  asm volatile (

    /* ----- Register File load ----- */

    // DRAM base address
    "li t0, 0x80000000\n\t"

    // Load values into Register File
    "li t1, 0x00000000\n\t"
    "li t2, 0x11111111\n\t"
    "li t3, 0x22222222\n\t"
    "li t4, 0x33333333\n\t"
    "li t5, 0x44444444\n\t"
    "li t6, 0x55555555\n\t"

    "li a0, 0x66666666\n\t"
    "li a1, 0x77777777\n\t"
    "li a2, 0x88888888\n\t"
    "li a3, 0x99999999\n\t"
    "li a4, 0xaaaaaaaa\n\t"
    "li a5, 0xbbbbbbbb\n\t"
    "li a6, 0xcccccccc\n\t"
    "li a7, 0xdddddddd\n\t"

    /* ----- Store sequence ----- */

    "sw t1,  0(t0)\n\t"
    "sw t2,  4(t0)\n\t"
    "sw t3,  8(t0)\n\t"
    "sw t4, 12(t0)\n\t"
    "sw t5, 16(t0)\n\t"
    "sw t6, 20(t0)\n\t"

    "sw a0, 24(t0)\n\t"
    "sw a1, 28(t0)\n\t"
    "sw a2, 32(t0)\n\t"
    "sw a3, 36(t0)\n\t"
    "sw a4, 40(t0)\n\t"
    "sw a5, 44(t0)\n\t"
    "sw a6, 48(t0)\n\t"
    "sw a7, 52(t0)\n\t"

    :
    :
    : "t0",
      "t1", "t2", "t3", "t4", "t5", "t6",
      "a0", "a1", "a2", "a3",
      "a4", "a5", "a6", "a7",
      "memory"
  );

  // 59 Clock cycles to write all the samples

#endif

  return 0;
}

/**
 * @brief Copies an array of 32-bit integers from source to destination.
 *
 * Copies `len` elements of type `int32_t` from `src` to `dest`.
 *
 * @param dest Pointer to the destination array.
 * @param src  Pointer to the source array.
 * @param len  Number of 32-bit elements to copy.
 *
 * @return Pointer to the destination array (`dest`).
 *
 * @note Unlike standard `memcpy`, `len` is expressed in elements
 *       (32-bit integers), not in bytes.
 * @note The source and destination memory regions must not overlap.
 */
volatile int32_t *memcpy32 (int32_t *dest, const int32_t *src, size_t len){
  int32_t *d = dest;
  const int32_t *s = src;

  while (len--) {
    *d++ = *s++;
  }

  return dest;
}