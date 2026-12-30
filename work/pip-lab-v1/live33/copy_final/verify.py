"""Offline aggregate of the version 2 copy checks and version 3 receipt gate."""
from pathlib import Path
from hashlib import sha256
import runpy,json,sys
ROOT=Path(__file__).resolve().parent

def result(fname):
    return runpy.run_path(str(ROOT/fname))['verify']

def verify():
    receipt=result('receipts.py')()
    recovery=result('critic/verify.py')()
    ownership=result('reference/verify.py')()
    guard=result('gate.py')(receipt)
    assert recovery['original_cases']==7 and recovery['additional_cases']==4
    assert recovery['cases']['transient']['original_restored']
    assert ownership['owner_losses']==3 and len(ownership['synthetic_cases'])==10
    assert len(guard['switch3_receipt_only_blocked'])==3
    assert all(not item['actual_launch'] for item in receipt.values())
    return dict(receipts=receipt,recovery=recovery,ownership=ownership,receipt_gate=guard)
if __name__=='__main__':
    r=verify()
    encoded=(json.dumps(r,indent=2,sort_keys=True)+'\n').encode('ascii')
    path=ROOT/'Cases.json'
    if sys.argv[1:]==['--record']:
        with path.open('xb') as f:
            f.write(encoded)
    assert encoded==path.read_bytes()
    print(json.dumps(dict(recovery=11,receipts=5,ownership=10,owner_writes_lost=3,
                         switch3_receipt_conflicts_held=3,evidence=sha256(encoded).hexdigest())))
