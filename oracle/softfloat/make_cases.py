"""Write tests/data/softfloat_cases.txt: cases run through the ORIGINAL routines.

    python3 make_cases.py [n_per_op] [seed]        (needs oracle/build/emu2 and SFH.COM)

Line format:  op t d i -> r64 f32   (hexadecimal; t, d, r64 are double bit patterns,
i is the integer / float argument, f32 the float stored by st32; unused fields are 0)
"""
import os
import sys

import cases
import harness

OUT = os.path.join(harness.ROOT, 'tests', 'data', 'softfloat_cases.txt')

if __name__ == '__main__':
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
    seed = int(sys.argv[2]) if len(sys.argv) > 2 else 20261015
    recs = cases.cases(seed, n, harness.OPS)
    res = harness.run(recs)
    with open(OUT, 'w') as f:
        f.write('# Soft-float cases run through the original routines of NFL.EXE 2.01 (segment 13F3)\n')
        f.write('# with oracle/softfloat (harness SFH.COM in emu2); seed %d, %d cases per op.\n' % (seed, n))
        f.write('# op t d i -> r64 f32  (hex; see oracle/softfloat/make_cases.py)\n')
        for (op, t, d, i), (r64, f32) in zip(recs, res):
            f.write('%s %x %x %x -> %x %x\n' % (op, t, d, i & 0xFFFFFFFF, r64, f32))
    print(OUT, len(recs))
