"""Record the game runtime's results for generated cases (tests/data/crt_cases.txt).

    python3 make_crt_cases.py N SEED > ../../tests/data/crt_cases.txt
    python3 make_crt_cases.py N SEED --check     only compare original and model, print mismatches
    python3 make_crt_cases.py N SEED --printf > ../../tests/data/printf_cases.txt
                                                 sprintf cases (cases.generate_printf)

The cases are cases.generate(N, SEED); the file keeps one SHA-256 per block of BLOCK cases
of the original's results, so the test suite can regenerate the cases and check the model
without the emulator. Needs oracle/build/CRTH.EXE (oracle/setup.sh).
"""
import hashlib
import sys

import crt_cases as cases
import crt_harness as harness

BLOCK = 1000


def block_digest(results):
    h = hashlib.sha256()
    for r in results:
        for part in r:
            h.update(len(part).to_bytes(2, 'little') + part)
    return h.hexdigest()


def main():
    n, seed = int(sys.argv[1]), int(sys.argv[2])
    check = '--check' in sys.argv
    pf = '--printf' in sys.argv
    gen = 'generate_printf' if pf else 'generate'
    cs = getattr(cases, gen)(n, seed)
    orig = []
    for b in harness.batches(cs):
        orig += harness.run(b)
    bad = 0
    for k, (c, got) in enumerate(zip(cs, orig)):
        if harness.model(c) != got:
            bad += 1
            if bad <= 10:
                print('mismatch case %d: %r' % (k, c if c[0] != 'file' else c[:3]), file=sys.stderr)
    print('%d cases, %d differ from the model' % (n, bad), file=sys.stderr)
    if check:
        sys.exit(1 if bad else 0)
    print('# C-runtime harness (oracle/crt): the game runtime\'s results for cases.%s(%d, %d),' % (gen, n, seed))
    print('# SHA-256 of each block of %d cases (make_crt_cases.py block_digest)' % BLOCK)
    print('n %d seed %d block %d' % (n, seed, BLOCK))
    for i in range(0, n, BLOCK):
        print('%d %s' % (i, block_digest(orig[i:i + BLOCK])))


if __name__ == '__main__':
    main()
