"""Recheck in an isolated Python 3.12 process with a local cached solders wheel."""
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def check():
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3,12)):
        raise RuntimeError('use Python 3.12 -B -I -S')
    cmd = ['uv','run','--quiet','--offline','--no-config','--no-project','--isolated',
           '--no-python-downloads','--python',sys.executable,'--no-build',
           '--default-index','https://pypi.org/simple','--with','solders==0.29.0',
           'python','-B','-I',str(HERE/'proof.py')]
    # The package index is only the cache namespace. A missing wheel must fail offline.
    return json.loads(subprocess.run(cmd, cwd=HERE, check=True, stdout=subprocess.PIPE,
                                     timeout=90).stdout)


if __name__ == '__main__':
    actual = check()
    assert actual == json.loads((HERE/'Result.json').read_bytes())
    print('Verified full Build decoder on both synthetic programs, both legs and mismatch controls.')
