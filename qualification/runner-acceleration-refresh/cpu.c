#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#if defined(__x86_64__)
#include <immintrin.h>
__attribute__((target("sse2"),noinline))
static void sse(const uint32_t *a, const uint32_t *b, uint32_t *out) {
  for (int i=0;i<16;i+=4) _mm_storeu_si128((__m128i *)(out+i),_mm_add_epi32(_mm_loadu_si128((const __m128i *)(a+i)),_mm_loadu_si128((const __m128i *)(b+i))));
}
__attribute__((target("avx2"),noinline))
static void avx(const uint32_t *a, const uint32_t *b, uint32_t *out) {
  for (int i=0;i<16;i+=8) _mm256_storeu_si256((__m256i *)(out+i),_mm256_add_epi32(_mm256_loadu_si256((const __m256i *)(a+i)),_mm256_loadu_si256((const __m256i *)(b+i))));
}
__attribute__((target("avx512f"),noinline))
static void avx512(const uint32_t *a, const uint32_t *b, uint32_t *out) {
  _mm512_storeu_si512(out,_mm512_add_epi32(_mm512_loadu_si512(a),_mm512_loadu_si512(b)));
}
#elif defined(__aarch64__) || defined(__arm64__)
#include <arm_neon.h>
static void neon(const uint32_t *a, const uint32_t *b, uint32_t *out) {
  for (int i=0;i<16;i+=4) vst1q_u32(out+i,vaddq_u32(vld1q_u32(a+i),vld1q_u32(b+i)));
}
#endif
#ifdef __APPLE__
#include <Accelerate/Accelerate.h>
#endif
static int check(const char *label, int enabled, void (*fn)(const uint32_t *,const uint32_t *,uint32_t *)) {
  if (!enabled) {printf("CPU_ORACLE %s NOT_ADVERTISED\n",label);return 0;}
  uint32_t a[16],b[16],out[16]; unsigned bad=0;
  for (int i=0;i<16;i++){a[i]=0xffffffffu-(uint32_t)i;b[i]=3u*(uint32_t)i+7u;out[i]=0;}
  fn(a,b,out);
  for (int i=0;i<16;i++) if(out[i] != (uint32_t)(2*i+6)) bad++;
  printf("CPU_ORACLE %s %s lanes=16 mismatches=%u\n",label,bad?"FAIL":"PASS",bad);
  return bad!=0;
}
int main(void) {
  int bad=0;
#if defined(__x86_64__)
  __builtin_cpu_init();
  bad|=check("SSE2",__builtin_cpu_supports("sse2"),sse);
  bad|=check("AVX2",__builtin_cpu_supports("avx2"),avx);
  bad|=check("AVX512F",__builtin_cpu_supports("avx512f"),avx512);
  printf("CPU_FEATURE AES=%d FMA=%d\n",!!__builtin_cpu_supports("aes"),!!__builtin_cpu_supports("fma"));
#elif defined(__aarch64__) || defined(__arm64__)
  bad|=check("NEON",1,neon);
#else
  puts("CPU_ORACLE UNKNOWN_ARCH NOT_RUN");
#endif
#ifdef __APPLE__
  float a[16],b[16],out[16];unsigned m=0;
  for(int i=0;i<16;i++){a[i]=i;b[i]=2*i;out[i]=0;}
  vDSP_vadd(a,1,b,1,out,1,16);
  for(int i=0;i<16;i++) if(out[i]!=3*i)m++;
  printf("CPU_ORACLE Accelerate_vDSP %s lanes=16 mismatches=%u\n",m?"FAIL":"PASS",m);
  bad|=m!=0;
#endif
  return bad;
}
