"""Adversarial diagnostic following v2. Synthetic, offline, no external dependencies."""
from pathlib import Path
import sys
import dataclasses
from fractions import Fraction

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/'v2'))
import challenge as c

V2 = '875c6b0e0c843f3da47a9702825981ecc12a5e03467abdae9e9d3e5fffbf9095'
def fingerprint():
    names = ('Contrast.md', 'contrast.py', 'v2/Receipt.json', 'v2/Freeze.json')
    hashes = {f:c.digest((ROOT/f).read_bytes()) for f in names}
    c.need(hashes['v2/Receipt.json'] == V2)
    c.need(c.json.loads((ROOT / 'v2/Freeze.json').read_bytes())['source'] == c.lock())
    c.need(c.json.loads((ROOT / 'v2/Receipt.json').read_bytes())['seal'] == hashes['v2/Freeze.json'])
    return hashes

def unique(name, data):
    path = ROOT/name
    c.need(path.resolve() == path and path.parent == ROOT)
    with path.open("xb") as f:
        f.write(data)


def run():
    totals = {}
    def accumulate(key, t, ids, truth, hidden=False):
        v = totals.setdefault(key,{})
        for k,val in c.summary(ids,truth,hidden,t).items():
            v[k] = v.get(k,0)+val
    for i in range(c.N):
        t, _, feed, truth = c.make(i)
        base = [m for m in feed if m.source == 'base']
        valid = c.select(base, t)
        c.need(valid == list(c.IDs))
        for group in ('A','B','AB'):
            for count in (1,2,5,10,50):
                raw = [dataclasses.replace(item,source='current'+str(k)) for item in base
                       for k in range(count if item.parent[0] in group else 1)]
                c.need(c.select(raw,t)==valid)
                accumulate(f'{group}:{count}', t, c.select(raw,t,aliases='current'), truth)
        wins = [q for q in valid if truth[q].outcome > 0]
        losses = sorted(set(valid) - set(wins))
        for name, bias in (('losses',0),('wins',5),('even',2+i%2)):
            missing = set(wins[:bias]) | set(losses[:5-bias])
            changed = {k:dataclasses.replace(v,hidden=k in missing) for k,v in truth.items()}
            accumulate(name,t,valid,changed,True)
        for delta in (0, -1):
            delayed = [dataclasses.replace(q, event=t+delta) if q.source=='revision' else q for q in feed]
            for name, kw in (('event',dict(use_receipt=False)),('arrival',dict(inclusive=True)),('both',{})):
                choice = c.select(delayed,t,**kw)
                c.need(choice == (wins if name=='event' and delta==-1 else valid))
                accumulate(f'{name}:{delta}',t,choice,truth)
    outcomes = {}
    for key,row in totals.items():
        full = c.generic(row)
        if key in ('losses','wins','even'):
            c.need(row['missing']==600 and row['priced']==1800)
            gross = Fraction(200*{'losses':600,'wins':-600,'even':0}[key],1800)
        else:
            group,scale = key.split(':')
            n=int(scale)
            if n > 0:
                a=n if 'A' in group else 1
                b=n if 'B' in group else 1
                gross=Fraction(120*(a-b),a+b)
                c.need(row['attempts']==1200*(a+b) and row['parent_minutes']==2400)
            else:
                gross=200 if key=='event:-1' else 0
        for charge in c.CHARGES:
            block = full['charges'][str(charge)]
            c.need(Fraction(block['visible'])==gross-charge, key)
            if row['missing']:
                c.need(block['full_known_only'] is None and Fraction(block['truth'])==-charge)
        outcomes[key]=full
    c.need(len(outcomes)==24)
    return outcomes


if __name__=='__main__':
    c.need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
           sys.version_info[:2]==(3,12) and __debug__)
    cmd,*more=sys.argv[1:]
    path=ROOT/'ContrastFreeze.json'
    current=fingerprint()
    if cmd=='freeze' and not more:
        c.need(not (ROOT/'ContrastResults.json').exists())
        seal=c.blob(dict(when=c.utc(),inputs=current))
        unique(path.name,seal)
        print('frozen',c.digest(seal))
    else:
        c.need(cmd in ('score','check') and len(more)==1)
        seal=path.read_bytes()
        c.need(c.digest(seal)==more[0] and c.json.loads(seal)['inputs']==current)
        outcomes=run()
        payload=c.blob(dict(synthetic=True,seal=more[0],cases=outcomes))
        if cmd=='score':
            unique('ContrastResults.json',payload)
        c.need((ROOT/'ContrastResults.json').read_bytes()==payload)
        print('checked',c.digest(payload),len(outcomes))
