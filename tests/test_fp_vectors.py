"""The soft-float test vectors are present and parse (the port's soft-float tests use them)."""
from conftest import ROOT


def test_fp_vectors_parse():
    ops = {}
    for line in (ROOT / 'tests' / 'data' / 'fp_vectors.txt').read_text().splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        ops[line.split()[0]] = ops.get(line.split()[0], 0) + 1
    assert ops, 'no vectors'
