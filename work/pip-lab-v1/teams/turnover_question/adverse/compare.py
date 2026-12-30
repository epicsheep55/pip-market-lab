"""Run the approved local synthetic functions only. No price files or wallet imports."""
from pathlib import Path
from hashlib import sha256
import json, sys, runpy
HERE=Path(__file__).resolve().parent
def fingerprint(p):
    return sha256(p.read_bytes()).hexdigest()

if __name__=='__main__':
    if not (sys.version_info[:2]==(3,12) and sys.dont_write_bytecode):
        raise ValueError('Use Python 3.12 -B')
    path=HERE.parent/'replay.py'
    probe=HERE/'probe.py'
    expected=HERE/'Expected.json'
    if fingerprint(path)!=sys.argv[1] or fingerprint(expected)!='317ad075141c3179a01f2cc6bc1cb890597342d7e4dc530df060504549e98d38':
        raise ValueError('pin mismatch')
    basis=json.loads(expected.read_bytes())
    if fingerprint(probe)!=basis['probe']:
        raise ValueError('probe changed')
    ns=runpy.run_path(str(probe))
    candidate=runpy.run_path(str(path))
    if ns['test'](candidate)!=basis:
        raise ValueError('reference drift')
    print(json.dumps(dict(candidate=fingerprint(path),probe=basis['probe'],adapter=fingerprint(Path(__file__)),
                          expected=fingerprint(expected),matched=basis['cases']),sort_keys=True,indent=2))

