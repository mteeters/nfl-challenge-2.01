# Software floating point

The game never uses an 8087. All floating point goes through a stack-based software library in the C runtime (segment 13F3). Doubles live on the CPU stack; each helper pops its operands and pushes the result. The semantics below were confirmed by logging every call into 13F3 during game R01 (emu2 EMU2_CALLLOG, 915,000 runtime calls) and comparing inputs and outputs.

## HELPERS USED BY THE GAME CODE          (T = top of the FP stack, D = the value below it)

```text
13F3:0143  ld64  push *(double far *)p
13F3:0648  ld32  push (double) *(float far *)p
13F3:068E  st32  *(float far *)p = value  (value stays on the stack; callers drop it)
13F3:03E9  i2d   int  -> double           13F3:03D8  l2d   long -> double
13F3:03B3  ul2d  unsigned long -> double (only in rand())
13F3:0254  d2i   double -> int  (truncates toward zero)
13F3:0294  d2l   double -> long (truncates toward zero)
13F3:0426  mul   T * D          13F3:04EC  div   T / D
13F3:02F1  add   T + D          13F3:02E8  sub   D - T
13F3:0244  neg   -T
13F3:05A7  T == D   05B7 T > D   05BF T >= D   05C7 T < D   05CF T <= D   (push 1 / 0)
13F3:00E7 and 13F3:07DC are switch() dispatchers (jump tables inline after the call);
the lifter decodes both.
```

The pseudo-C (analysis/c/\*.c) writes these with their real operand order: "(a / b)" means a is T. Local variables of type float appear as st32(&Lxx, ...) / f32(&Lxx).

## 1. ALL float VARIABLES ARE 32-BIT

Every float variable in the game is stored as a 4-byte float (st32/ld32). Intermediate expressions are evaluated in double, then rounded to float when stored. The game code never stores a double, so every assignment to a float variable rounds.

## 2. ARITHMETIC IS NOT IEEE ROUND-TO-NEAREST

```text
Compared with Python's IEEE doubles on the same inputs (R01, all calls):
  mul   7,291 exact, 654 one ulp smaller
  div   3,968 exact, 308 one ulp smaller, 88 two ulps smaller
  add   2,967 exact, 5 one ulp smaller
  sub   3,614 exact
When they differ, the result is always smaller in magnitude than the IEEE result, which
points to truncation of the extra bits instead of rounding. Phase 3 will reproduce the
exact algorithms from the code at 13F3:0426 (mul), 13F3:04EC (div) and 13F3:02F1 / 02E8
(add/sub); tests/data/fp_vectors.txt holds the test cases.
```

## 3. DOUBLE -> FLOAT STORE (st32) ROUNDS HALF UP, AND HAS AN OVERFLOW BUG

```text
13,670 stores matched round-to-nearest; the 94 others are:
- exact ties round away from zero instead of to even
    2151.5001220703125 -> 2151.500244140625 (IEEE gives 2151.5)
- when rounding carries out of the mantissa (value just below a power of two), the
  exponent is not adjusted and the result becomes about +/-6.8e38:
    -0.4999999999999999 -> -6.805646932770577e+38
     63.999999999999986 ->  6.805646932770577e+38
  These values then flow into the game's calculations (for example they make d2i
  return 0, see 4).
```

## 4. DOUBLE -> INT (d2i) ON OVERFLOW RETURNS 0

4,881 conversions truncate as C does; the 14 others were huge values (6.8e38, 2.0e37) that came back as 0.

## 5. ROUNDING HELPER

round_d (130A:0204): x > 0 ? (int)(x + 0.5) : (int)(x - 0.5), using the soft-float add.

6. rand() ITSELF r = (unsigned long)(state >> 16) -> ul2d, then divided by 65536.0 with the soft div. rand10000 = (int)(r \* 10000.0) + 1 and random_n(n) = (int)(r \* n), both through the soft mul and d2i. Since r = k / 65536 exactly, these products are exact and the soft-float quirks do not change rand10000 or random_n.

[tests/data/fp_vectors.txt](../../tests/data/fp_vectors.txt): up to 3,000 distinct captured cases per operation (operands and result bit patterns) for testing the Python soft-float.
