"""Build SFH.COM: the harness shell + segment 13F3 (soft float) copied from NFL.EXE.

    python3 build.py [NFL.EXE] [OUT]      defaults: $NFL_GAME/NFL.EXE (or game/NFL.EXE), oracle/build/SFH.COM
"""
import hashlib
import os
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NFL_EXE_MD5 = 'f5f17462baf4cfe1f5d5bf15be14ae7a'
RT_SEG, RT_LEN = 0x13F3, 0x720


def runtime_bytes(exe_path):
    d = open(exe_path, 'rb').read()
    if hashlib.md5(d).hexdigest() != NFL_EXE_MD5:
        raise SystemExit('%s is not the original NFL.EXE 2.01' % exe_path)
    hdr = struct.unpack_from('<H', d, 8)[0] * 16
    return d[hdr + RT_SEG * 16: hdr + RT_SEG * 16 + RT_LEN]


def build(exe_path, out_path):
    shell = open(os.path.join(HERE, 'sfh_shell.bin'), 'rb').read()
    assert len(shell) == 0xF00, len(shell)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, 'wb') as f:
        f.write(shell + runtime_bytes(exe_path))
    return out_path


def default_exe():
    return os.path.join(os.environ.get('NFL_GAME', os.path.join(ROOT, 'game')), 'NFL.EXE')


if __name__ == '__main__':
    exe = sys.argv[1] if len(sys.argv) > 1 else default_exe()
    out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(ROOT, 'oracle', 'build', 'SFH.COM')
    print(build(exe, out))
