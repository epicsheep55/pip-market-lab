"""PIP-120. Check two independently written feasibility outputs before replay."""
from pathlib import Path
from datetime import datetime
from hashlib import sha256
import json,sys,time
here=Path(__file__).resolve().parent
lab=here.parent
def get(f):
    p=lab/f
    assert p.resolve()==p
    b=p.read_bytes();return json.loads(b),sha256(b).hexdigest()
a,one=get('sol_case/Capacity.json')
b,two=get('teams/sol_hour_capacity/Counts.json')
assert __debug__ and sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12)
assert one=='657862f45307d8c969816917dd203b30ad822aa0fa3e6d119fd2702db176c4e5'and a['spec']['design']==b['design_sha256']=='e2b375f4258e463a456eada049a555c01dac3a8fa761467189682dbdcdc5b0d0'
assert b['test_status']=='passed'and b['source_rows']==19560 and b['gas_only']=={'standard':210,'stress':89,'ceiling':89,'free':None}
assert a['results']['gas']=={'21000':210,'50000':89}
seen=set()
for row in b['counts']:
    k=f"{row['total_micro']}/{row['window']}/{row['rule']}"
    assert k not in seen
    seen.add(k)
    other=dict(signals=row['signals'],joint=row['untouched_both'],loose=row['loose'],greedy=row['greedy_13h'],
               first=int(datetime.fromisoformat(row['first_joint_utc']).timestamp())if row['first_joint_utc']else None)
    assert a['results']['measurements'][k]==other
    assert row['below_100']==(other['loose']<100)
assert len(seen)==len(a['results']['measurements'])==18
proof=dict(operator=one,independent=two,matching_inputs=len(seen),matching_fields=5*len(seen),standard_max=210,ceiling_max=89)
f=here/'CapacityProof.json'
if not f.exists():
    with f.open('xb')as h:h.write((json.dumps(dict(observed=int(time.time()),result=proof),indent=2)+'\n').encode())
x,digest=get('sol_case/CapacityProof.json')
assert x['result']==proof
print('verified',digest,proof)
