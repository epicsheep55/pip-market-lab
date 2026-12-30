"""Verify every illustrated parity boundary against the other team's own calculation."""
from pathlib import Path
import hashlib,json,csv
root=Path(__file__).parent
other=root.parent/'teams/price_limits'
def read(path,signature):
    contents=path.read_bytes()
    if hashlib.sha256(contents).hexdigest()!=signature:raise ValueError('evidence changed')
    return contents.decode('utf8')
def match():
    a=read(root/'Bounds.json','6e80b568b7c4c386f94b559f0bd9c01e8e109cda24d060f146c2c2fdb71e71d5')
    b=read(other/'Grid.csv','573f8772d7e03b35f4da3c38dd5666bb60ebe49c4d384f08faad4a023eeb9022')
    groups={(g['plan']//10000,g['width'],g['created']):g for g in json.loads(a)['grid']
            if g['rate']==10000 and g['fee']==50000}
    if len(groups)!=24:raise ValueError('group count')
    checked=0
    for row in csv.DictReader(b.splitlines()):
        new={'neither':'none','bridge':'bridge_only'}.get(row['new_accounts'],row['new_accounts'])
        g=groups.pop((int(row['target_cents']),int(row['target_bytes']),new))
        rule='preliminary' if row['reason']=='reserve' else 'stop'
        assert int(row['recoveries'])==0
        assert int(row['passes'])==g['possible']==int(row['last_pass'])-99
        assert int(row['first_fail'])==g['possible']+100
        assert g['changes'][1]==[g['possible']+100,rule]
        assert g['changes'][-1]==[7921,'preliminary']
        assert int(row['reserve'])==3080
        assert g['possible']+int(row['stop'])+3080==10901
        assert int(row['size'])==int(row['reverse'])==0
        checked+=10901
    if groups:raise ValueError('unmatched groups')
    return dict(main=hashlib.sha256(a.encode()).hexdigest(),independent=hashlib.sha256(b.encode()).hexdigest(),
                groups=24,cent_grid=checked,mismatches=0,
                check='Transitions, failure causes and passing counts at parity, fixed 50000 entry fee')
if __name__=='__main__':
    if not __debug__:raise RuntimeError('checks required')
    receipt=(json.dumps(match(),indent=2)+'\n').encode()
    f=root/'Matched.json'
    if f.exists():
        if f.read_bytes()!=receipt:raise RuntimeError('does not match')
    else:
        with f.open('xb') as h:h.write(receipt)
    print(hashlib.sha256(receipt).hexdigest())
