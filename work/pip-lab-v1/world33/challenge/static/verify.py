"""Checks the exact observed issue. Uses source text and data only."""
from pathlib import Path
from hashlib import sha256
import json
import runpy
import sys

HERE=Path(__file__).resolve().parent
def replay():
    runpy.run_path(str(HERE.parent/'verify.py'))['boundary']()
    output=runpy.run_path(str(HERE/'pages.py'))['review']()
    for owner in ('reference','critic'):
        script=HERE.parent/owner/'released/verify.py'
        output[owner]=runpy.run_path(str(script))['verify']()
    assert output['reference']['digest']==output['pages']['visual/Stocks.html']
    assert output['critic']['mutations_refused']==8
    assert output['synthetic_refusals']==22
    return (json.dumps(output,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('ascii')
if __name__=='__main__':
    data=replay()
    assert data==(HERE/'Receipt.json').read_bytes()
    print('Static projection reproduced',sha256(data).hexdigest())
