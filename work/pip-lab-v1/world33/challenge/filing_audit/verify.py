"""Reproduce the independent N-PORT summary."""
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

PIN='d01d3867a9ab74baf6a6b602636cb43c955b7c042970d2bdc650716d9aa59d36'
HERE=Path(__file__).resolve().parent

def verify():
    if not __debug__ or not sys.flags.isolated or not sys.flags.no_site:
        raise RuntimeError('Python 3.12 -B -I -S required')
    result=runpy.run_path(str(HERE/'audit.py'))['replay']()
    b=(json.dumps(result,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    assert (HERE/'Receipt.json').read_bytes()==b and sha256(b).hexdigest()==PIN
    return dict(digest=PIN,retained=result['all_funds_total_retained_positions'],
                by_security=result['all_funds_unique_identifiers_across_dates'],pair=result['vt_acwi'])
if __name__=='__main__':print(json.dumps(verify(),sort_keys=True))
