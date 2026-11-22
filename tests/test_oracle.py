"""The oracle patches reproduce NFL_DET.EXE from the original NFL.EXE."""
import hashlib
import subprocess
import sys

from conftest import ORACLE

NFL_DET_MD5 = '3f73721fe7c9c9a7074d9ede3fb8c90d'


def test_make_patch_builds_nfl_det(game, tmp_path):
    out = tmp_path / 'NFL_DET.EXE'
    subprocess.run([sys.executable, str(ORACLE / 'seedpatch' / 'make_patch.py'), str(game / 'NFL.EXE'),
                    str(out), 'seed', 'clock', 'init'], check=True, capture_output=True)
    assert hashlib.md5(out.read_bytes()).hexdigest() == NFL_DET_MD5


def test_seedpatch_binaries_match_sources(tmp_path):
    """The committed .bin files are the assembled .asm sources (needs nasm; skipped otherwise)."""
    import shutil
    import pytest
    if not shutil.which('nasm'):
        pytest.skip('nasm not installed')
    for name in ('seed', 'init', 'clock'):
        out = tmp_path / (name + '.bin')
        subprocess.run(['nasm', '-f', 'bin', str(ORACLE / 'seedpatch' / (name + '.asm')), '-o', str(out)], check=True)
        assert out.read_bytes() == (ORACLE / 'seedpatch' / (name + '.bin')).read_bytes(), name
