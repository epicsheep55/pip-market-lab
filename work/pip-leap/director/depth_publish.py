"""Public Depth coverage for a specific, explicitly authorized release list."""
from depth_contract import coverage
from pathlib import Path
from hashlib import sha256
import json

D=Path(__file__).resolve().parent


def publish(label,entries):
    # A sequence preserves duplicate label mistakes.
    packets=list(entries)
    out=coverage(packets)
    for filename in ['depth_bounds.py','depth_contract.py']:
        out[filename]=sha256((D/filename).read_bytes()).hexdigest()
    data=(json.dumps(out,indent=2)+'\n').encode()
    assert label.isalnum()
    dest=D/f'depth-coverage-{label}.json'
    if dest.exists():assert data==dest.read_bytes()
    else:
        with dest.open('xb')as f:f.write(data)
    print(dest.name,sha256(data).hexdigest())
    print({k:v for k,v in out.items() if k not in ('hashes','events','pending_or_unreleased')})
    print(out['events'])
