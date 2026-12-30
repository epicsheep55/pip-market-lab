"""Only read verified output files, not market inputs or software that generated trades."""
from pathlib import Path
import hashlib,json
root=Path(__file__).resolve().parent
agent=root.parent/'teams/sol_hour_replay'
def read(f,h):
    assert f==f.resolve()
    b=f.read_bytes()
    assert hashlib.sha256(b).hexdigest()==h
    return json.loads(b)
L='5a441297421eaef89258e2d8ebf90e6f1e9f1e76ed3dcf7e03c42893ab07081d'
A='7ba8c6c60e04cfacd4931da09d289791780984668e58b1103dae8e2a62f13c23'
B='95572d269c03b491fc3b2d67a91124d2afc562b6050cb7b2b2e8807d1a5b2c44'
x=read(root/'Outcomes.json',A)
y=read(agent/'Summary.json',B)
ledger=read(root/'Ledger.json',L);alt=read(agent/'Ledger.json',L)
assert ledger==alt and len(ledger)==96 and set(ledger)==set(x['results'])==set(y)
assert x['ledger']==L
keys=dict(initial_cash='cash_start',held_lamports='gas',final_cash='cash',marked='marked',untouched='untouched',over_holdings='vs_untouched',over_start='vs_cash',event='event',event_fees='gas_event_costs',sales='sales',positive='positive',stops='stops',without_best='less_best')
cases=[]
for k,v in x['results'].items():
    other=y[k]
    for u,w in keys.items():assert v[u]==other[w] and type(v[u])is type(other[w])
    c=v['entries']
    q=other['decisions']
    assert set(c)<=set(['signals','busy','first_limit','recheck','sold'])
    for u,w in zip(('signals','busy','first_limit','recheck','sold'),('signals','occupied','close_reservation_failed','opening_reservation_failed','entered')):
        assert c.get(u,0)==q.get(w,0)
    assert q.get('queued',0)==c.get('sold',0)+c.get('recheck',0)
    assert other['recovered']==sum(row[6] for row in ledger[k])
    assert other['best']==max((row[-1]for row in ledger[k]),default=None)
    assert v['unresolved']==0 and v['sales']==len(ledger[k])
    assert v['event']==sum(row[-1]for row in ledger[k])
    assert v['final_cash']-v['initial_cash']==v['event']+v['event_fees']
    if '/full/'in k and not k.endswith('passive'):cases.append((k,v['event'],v['over_holdings'],v['over_start']))
assert len(cases)==24
out=dict(paths=len(ledger),with_sales=sum(bool(rows)for rows in ledger.values()),max_sales=max(map(len,ledger.values())),total_sales=sum(map(len,ledger.values())),ledger=L,summary=[A,B],matching_fields=(len(keys)+8)*len(ledger),unresolved=0)
for label,free in [('charged',False),('free',True)]:
    zz=[v for v in cases if ('/free/' in v[0])==free]
    out[label]=dict(paths=len(zz),event_positive=sum(x[1]>0 for x in zz),beat_initial_mix=sum(x[2]>0 for x in zz),beat_cash=sum(x[3]>0 for x in zz))
raw=(json.dumps(out,sort_keys=True,indent=2)+'\n').encode()
dest=root/'Compared.json'
if not dest.exists():
    with dest.open('xb')as f:f.write(raw)
assert dest.read_bytes()==raw
print(hashlib.sha256(raw).hexdigest(),out)
