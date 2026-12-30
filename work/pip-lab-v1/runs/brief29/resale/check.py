"""Aggregate reuse of prices already visible in the public watch-only samples."""
import hashlib, json, sys, time
from collections import Counter
from decimal import Decimal as D
from pathlib import Path
from datetime import datetime, UTC
assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[2]
BASE=LAB.parents[1]
LOOK=BASE/'outputs/crypto_consensus/runtime/mainnet'
PINS={
  "runs/brief29/resale/Plan.md": "a7259fce38ec1df61147fb6a2e087a26ddb072988bf957ed27c89b6a0ece3df9",
  "quote_lots/quantities.py": "a6d4e67b2d62987aa88696da6a072bc1207c17c257de3e40b362172de5b65563",
  "teams/brief29_review/restart/receipt.json": "aa36d7569a9767de94c469ee682b5dd833f790ec9cf7b9267b5b52f0876743fa",
  "runs/brief29/AfterRestart.json": "a1a87419e6c899bdf6857ef6180888ed06e23991eaea3a285eaa0fc13508ba84"
}
def digest(path):
    assert path.is_file() and path==path.resolve() and path.is_relative_to(LAB)
    return hashlib.sha256(path.read_bytes()).hexdigest()
for file,pin in PINS.items():assert digest(LAB/file)==pin
sys.path.insert(0,str(LAB/'quote_lots'))
import quantities as q
sys.path.pop(0)
assert Path(q.__file__)==LAB/'quote_lots/quantities.py'
receipt=json.loads((LAB/'teams/brief29_review/restart/receipt.json').read_bytes())
start,stop=receipt['start_inclusive'],receipt['end_exclusive']
last=stop+55*60
assert datetime.fromtimestamp(last,UTC).isoformat()=='2026-12-29T19:48:05+00:00'
def pool(r):
    e=r.get('evidence') or {}
    fields=tuple(e.get(k) for k in ('mint','pair','quote_mint','dex_id','token_program'))
    if not all(type(s)==str and s and s==s.strip() for s in fields):return
    if r.get('mint')!=fields[0] or r.get('token_program')!=fields[-1]:return
    return fields

def account_ok(x):
    return 420000<=x['entry']<=800000 and max(D(1),x['price'])*x['entry']+6200<=800000

def chosen(r):
    if r['sniper_trigger']!='Entry trigger met' or r['quote_status']!='Two-way quote checked':return False
    e=r['evidence']
    return D(str(e['impact_pct']))<=1 and 100*(e['return_quote_raw']-6200)>=95*e['entry_quote_raw']

def decision(r):
    assert r['reference_only'] is True and r['roster']=='flip12-v1' and r['source']==r['mode']=='live'
    votes=r['votes']
    assert len(votes)==len(set(v['agent']for v in votes))==12
    assert all(v['vote'] in ('YES','NO')for v in votes)
    yes={v['agent'] for v in votes if v['vote']=='YES'}
    assert len(yes)==r['yes']
    grade,t=q.read_view(r)
    if t is not None:t['cost']=D(3100)
    return dict(at=r['at'],cycle=r['cycle'],clean=True,pool=pool(r),grade=grade,lot=t,
                joint={'WHALE_TRACKER','VOLUME_ANALYST'}<=yes,n=len(yes))

def aggregate(rs):
    anchors=[r for r in rs if r['at']<stop and chosen(r)]
    assert len(anchors)==12 and len({r['mint'] for r in anchors})==6
    assert all(not r['approved'] and not r['entered']for r in anchors)
    rows=[decision(r)for r in rs]
    assert len(rs)==len({(r['cycle'],r['mint'])for r in rs})
    groups={'outside':[],'within':[]}
    counts=Counter()
    for r in anchors:
        a=decision(r)
        assert a['lot'] and a['pool'] and a['lot']['par']
        amount=a['lot']['entry']
        counts[amount]+=1
        groups['within' if account_ok(a['lot']) else 'outside'].append(a)
    totals={}
    for k,group in groups.items():
        totals[k]=dict(count=len(group),assets=len({a['pool'][0] for a in group}),joint=sum(a['joint']for a in group),
                       top=max((a['n']for a in group),default=None),periods={})
        for lo,hi in ((15,30),(45,55)):
            tally=Counter()
            for a in group:
                if k=='outside':
                    tally['outside']+=1
                    continue
                matching=[x for x in rows if x['pool']==a['pool']]
                tally[q.compare(matching,a,lo*60,hi*60)['outcome']]+=1
            assert sum(tally.values())==len(group)
            totals[k]['periods'][f'{lo}-{hi}']=dict(tally)
    return dict(counts=totals,sizes_usdc_millionths=dict(counts))

def live():
    assert time.time()>=last+30, 'observations incomplete'
    assert LOOK==LOOK.resolve()
    data=[]
    for f in LOOK.glob('decisions*.jsonl'):
        assert f==f.resolve() and f.parent==LOOK
        for line in f.open('rb'):
            r=json.loads(line)
            if start<=r['at']<last:
                assert line.endswith(b'\n')
                data.append((r,line))
    data.sort(key=lambda p:p[0]['at'])
    prefix=b''.join(line for r,line in data if r['at']<stop)
    assert hashlib.sha256(prefix).hexdigest()==receipt['retained_lines_sha256']
    rows=[r for r,_ in data]
    assert sum(r['at']<stop for r in rows)==667
    assert rows[0]['at']-start<30 and last-rows[-1]['at']<=120
    spans=[b['at']-a['at']for a,b in zip(rows,rows[1:])]
    # No fabricated rows when coverage is sparse. An absent match is an unknown outcome.
    assert max(spans)<300,'verify extended gap before publication'
    out=aggregate(rows)
    out.update(rows=len(rows),start=start,stop=stop,last_exclusive=last,
               gaps_over_90s=sum(g>90 for g in spans),longest_gap_seconds=round(max(spans),3),
               prefix_sha=receipt['retained_lines_sha256'],
               retained_sha=hashlib.sha256(b''.join(line for _,line in data)).hexdigest(),
               pins=PINS,code=digest(HERE/'check.py'))
    return out

def test():
    def d(c,t,units,ret,principal=500000):
        return dict(cycle=c,at=t,clean=True,pool=('a','b','c','d','e'),lot=dict(
            units=units,buy=D(t-3),sale=D(t-1),price=D(1),cost=D(3100),par=True,
            entry=principal,proceeds=ret,scale=6))
    p=d(1,50,1000,495000)
    assert account_ok(p['lot']) and account_ok(d(1,50,1000,495000,793800)['lot'])
    assert not account_ok(d(1,50,1000,495000,793801)['lot'])
    assert not account_ok(d(1,50,1000,495000,419999)['lot'])
    for change,expect in (({},'same_assumed_covers'),({'units':999},'smaller_assumed_covers'),
                          ({'units':1001},'larger'),({'proceeds':506200},'same_assumed_unproven'),
                          ({'scale':5},'scale_mismatch'),({'buy':49},'unordered')):
        item=d(2,950,1000,506201)
        item['lot'].update(change)
        assert q.compare([p,item],p,900,1800)['outcome']==expect
    first=d(2,980,1001,506201)
    first['lot']=None
    second=d(3,1850,1000,506201)
    assert q.compare([p,first,second],p,900,1800)['outcome']=='later_quote'
    assert q.compare([p,second],p,900,1800)['outcome']=='same_assumed_covers'
    assert q.compare([p,second],p,2700,3300)['outcome']=='absent'
    assert q.compare([p,first,first],p,900,1800)['outcome']=='later_tie'
    print('14 synthetic classification checks passed',digest(HERE/'check.py'))
if __name__=='__main__':
    test()
    assert sys.argv[1:] in (['test'],['save'],['verify'])
    if sys.argv[1]!='test':
        out=live()
        raw=(json.dumps(out,sort_keys=True,indent=2)+'\n').encode()
        dest=HERE/'Coverage.json'
        if sys.argv[1]=='save':
            with dest.open('xb')as f:f.write(raw)
        assert dest.read_bytes()==raw
        print(out['counts'],out['sizes_usdc_millionths'],out['rows'],out['longest_gap_seconds'],digest(dest))
