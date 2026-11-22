"""The parity manifests are complete and well-formed (no game files needed)."""
import re
import sys

import pytest

from conftest import ORACLE, REFERENCE

sys.path.insert(0, str(ORACLE))
import parity  # noqa: E402

SETS = {'parity.txt': ('parity.txt', 900), 'parity_multi.txt': ('parity_multi.txt', 25)}


@pytest.mark.parametrize('manifest', sorted(SETS))
def test_manifest_matches_jobs(manifest):
    jobs, n = SETS[manifest]
    recs = parity.read_manifest(REFERENCE / 'parity' / manifest)
    names = parity.job_names(ORACLE / 'jobs' / jobs)
    assert len(names) == n and list(recs) == names
    for name, r in recs.items():
        for k in ('rng', 'stats', 'pbp'):
            assert re.fullmatch(r'[0-9a-f]{64}', r[k]), (name, k)
        assert r['draws'] > 1000, name
        assert r['score'], name


def test_multi_sessions_have_four_games():
    for name, r in parity.read_manifest(REFERENCE / 'parity' / 'parity_multi.txt').items():
        assert r['score'].count(';') == 3, name


def test_known_incomplete_stats():
    """The games that stop with the runtime's WRITE error (issue #3)."""
    recs = parity.read_manifest(REFERENCE / 'parity' / 'parity.txt')
    bad = sorted(n for n, r in recs.items() if 'STATS.LOG incomplete' in r['score'])
    assert bad == ['P0008', 'P0010', 'P0064', 'P0232', 'P0381', 'P0493', 'P0504', 'P0753']


def test_manifest_of_reference_set_agrees_with_files():
    """parity.py's digests of a stored reference set are reproducible (sanity check)."""
    a = parity.run_record(REFERENCE / 'color0' / 'R', 'R01')
    b = parity.run_record(REFERENCE / 'color0' / 'R', 'R01')
    assert a == b and a['draws'] == 3697 and 'incomplete' not in a['score']
