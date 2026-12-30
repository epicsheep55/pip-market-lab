"""Compare both fresh-start calculations. No market access."""
from pathlib import Path
from hashlib import sha256
from decimal import Decimal as D
import json,sys,csv
HOME=Path(__file__).resolve().parent
def read(p,expected,field):
    assert sha256(p.read_bytes()).hexdigest()==expected
    with p.open(encoding='ascii',newline='') as f:rows=list(csv.DictReader(f))
    index={(q['method'],q[field],q['start'],q['cost']):q for q in rows}
    assert len(rows)==len(index)==560
    return index
def compare():
    a=read(HOME/'Starts.csv','613a4bea226b0bdc4c933c584be9531dc79d37661a772a494c2418418f022828','horizon')
    b=read(HOME/'../../robust/restarts/Cases.csv','4647972f6e7f3e5da346c26d2e782ac04cddfc728a15fe67f39d0186cabc0193','months')
    assert a.keys()==b.keys()
    n=0
    successes=0
    for key,u in a.items():
        v=b[key]
        assert u['status']==v['status']=='settled'
        items=[('status','status'),('end','end'),('ending','end_usd'),('meets','passes'),('fees','fees_usd'),
               ('drawdown_pct','drawdown_pct'),('closed_sales','sales'),('refused_buys','refused'),('reason','reason')]
        if u['meets']=='1':
            successes+=1
            assert u['omitted_result']=='settled'
            items+=[('omitted_asset','omitted'),('omitted_ending','omit_end_usd'),('omitted_meets','omit_passes'),
                    ('gain_less_best_month','less_best_gain_usd'),('less_best_meets','less_best_passes')]
        for x,y in items:
            assert u[x]==v[y],(key,x,u[x],v[y])
            n+=1
        assert str(int(u['months_at_goal']==u['horizon']))==v['every_month']
        n+=1
    for q in json.loads((HOME/'Summary.json').read_bytes())['groups']:
        h=q['horizon']
        records={k:v for k,v in b.items() if k[:2]==(q['method'],str(h))}
        matches=[k[2] for k,v in records.items() if k[3]=='Base' and v['passes']=='1' and b[(*k[:3],'Stress')]['passes']=='1']
        assert sorted(matches)==q['met_at_both'] and q['paired_count']==len(matches)
        assert not any(m>='2022-01' for m in matches)
        assert q['non_overlapping_limit']==1
        assert max(int(s[:4])*12+int(s[-2:]) for s in matches)-min(int(s[:4])*12+int(s[-2:]) for s in matches)<h
        assert len(records)==2*q['starts']
        for tier in ('Base','Stress'):
            filtered=[r for k,r in records.items() if k[3]==tier]
            assert sum(int(r['passes']) for r in filtered)==q['tiers'][tier]['hits']
            assert not any(int(r['every_month']) for r in filtered)
    return dict(rows=len(a),matched_fields=n,goal_rows=successes,groups=4,orders=0,new_sales=0)
if __name__=='__main__':
    assert __debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    d=(json.dumps(compare(),indent=1,sort_keys=True)+'\n').encode('ascii')
    out=HOME/'Agreement.json'
    if sys.argv[1:]==['save']:
        with out.open('xb') as f:f.write(d)
    assert out.read_bytes()==d
    print(d.decode('ascii'))
