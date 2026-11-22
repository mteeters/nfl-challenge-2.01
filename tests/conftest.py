"""Shared fixtures: where the original game and the oracle build are."""
import hashlib
import os
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
REFERENCE = ROOT / 'reference'
ORACLE = ROOT / 'oracle'
NFL_EXE_MD5 = 'f5f17462baf4cfe1f5d5bf15be14ae7a'


def game_dir():
    return pathlib.Path(os.environ.get('NFL_GAME', ROOT / 'game'))


@pytest.fixture(scope='session')
def game():
    """Folder with the original game files; skips the test when it is not there."""
    d = game_dir()
    exe = d / 'NFL.EXE'
    if not exe.is_file():
        pytest.skip('original game not found (put it in game/ or set NFL_GAME)')
    if hashlib.md5(exe.read_bytes()).hexdigest() != NFL_EXE_MD5:
        pytest.skip('game/NFL.EXE is not the original 2.01')
    return d


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    """The public release leaves out reference/ (the original's captured games, 46 MB): a
    test that needs them skips instead of failing."""
    outcome = yield
    exc = outcome.excinfo
    if exc and issubclass(exc[0], FileNotFoundError) and not REFERENCE.exists() \
            and str(REFERENCE) in str(getattr(exc[1], 'filename', '') or exc[1]):
        outcome.force_exception(pytest.skip.Exception(
            'needs reference/ (the original game\'s captured runs, not in the public release)',
            _use_item_location=True))
