"""Immutable directory audit restricted to separately retained stages after R99."""
from collections import Counter
from pathlib import Path
from hashlib import sha256
import json
from roster import LEADS
from recover_receipts import validate

ROOT=Path(__file__).resolve().parent
CLAIM={
  "100": "7f514b6d83b2f070d2f055e6c84bca86f0ad3a21915e143cea52aedf0c8562b2",
  "102": "914d71e24b5a51fa6942c010317606ea175f7fdccb62bde53b5e221cee01dd4c",
  "104": "1b13dcc4ee88aefc6530a081074cbf25ca306e108fbbbeeba672ae03f21e11bb",
  "106": "f552937b7ab3ae0a4349f1c9d356980481a42777b25f19a1636a10de846db8ef",
  "108": "eecf77eaf5abab6ce8bdb88e60baefb939f21511a6f7fd4b9cf8fa9b3f76a2b4",
  "110": "e764cc2467f77c8bf95a1728438931d3235aa659af58913b42cf4bea333307d1",
  "112": "2a7bb04b99b60bf22b49d0c560b28759e89ce29f9f61ae8cf119500d4b76b151",
  "114": "6c804c032fb75ec45ad6200b532787282ea0f5b5ff29bcc388cd4ea162e47377",
  "116": "d8bebde4757ffab16283728c48324677b1c807b7c6c41b1774f1c436bbee8ace",
  "118": "dd0d377a8ab733467b6989c7d966ca1baa39e5de9e59e02d4bb0785e28bd508f",
  "120": "c1409f32e94b0ffd43d552119092dccd297b302e32a438af0307427c05c47a52"
}

def pair(n,contents):
    leaf=f"certified-r{n}-{n+1}.json"
    raw=(ROOT/leaf).read_bytes()
    digest=sha256(raw).hexdigest()
    assert digest==CLAIM[str(n)]
    record=json.loads(raw)
    stages=[f"r{n}",f"r{n+1}"]
    per=Counter()
    paired=assigned=0
    gaps={}
    for team,y in record['teams'].items():
        assert team in LEADS and y['lead_assignment_utc']<y['completion_receipt_utc']
        expected=f'r{n}-{n+1}.json'
        assert y['report']==f'../{team}/{expected}'
        names=set(LEADS[team].split())
        table,h=validate(team,expected,stages,names,contents)
        assert y['report_sha256']==h and table==y['receipts']
        assigned+=len(table)
        paired+=sum(len(v)==2 for v in table.values())
        for r in stages:
            returned={name for name,v in table.items() if r in v}
            assert len(returned)==y['per_round'][r]
            per[r]+=len(returned)
            if names!=returned:gaps[team+'/'+r]=sorted(names-returned)
    counts=dict(lead_reports=len(record['teams']),workers=assigned,roster=119,paired=paired,per_round=dict(per),completed=sum(per.values()))
    assert record['counts']==counts
    return dict(name=leaf,sha256=digest,**counts,absent_teams=sorted(set(LEADS)-set(record['teams'])),individual_gaps=gaps)

def audit():
    answers=set()
    pairs=[pair(n,answers) for n in range(100,121,2)]
    completed=sum(p['completed'] for p in pairs)
    assert completed==len(answers)==638
    return dict(first=100,last=121,completed=completed,uncredited=119*22-completed,lead_reports=sum(p['lead_reports'] for p in pairs),round_pairs=pairs,
      scope="Only summaries with retained, separately attributed stages count here. Other archived summaries are preserved and do not receive individual-stage credit. A distinct work summary does not establish independent evidence, simultaneity or processor use.")

if __name__=='__main__':
    out=audit()
    b=(json.dumps(out,indent=2)+'\n').encode()
    target=ROOT/'certified-reports-100-121.json'
    if target.exists():assert target.read_bytes()==b
    else:
        with target.open("xb") as fd:fd.write(b)
    print(target.name,out['completed'],out['lead_reports'],out['uncredited'],sha256(b).hexdigest())
