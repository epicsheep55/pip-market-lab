"""Read only PIP-80 and PIP-90 releases. Preserve all unobserved prices."""
from pathlib import Path
import sys,json,hashlib
from collections import Counter
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
FIRST=['4ba8c130b4d185231e870cdeabd6f36aa9e0ce01268867e9ca044d4056eddaba','ac511fdb8550237a352714a9ab91b9483310ea92d03b2dab0999364df584a985','0d761c92c273cf83c626c0754260f04341ac48fd3ceb8a8bf9f1feefec0674c7','55bfacaa861c7b9943313cc83068fd7c51a8e032471fdc62321fae4953373f2a']
def need(t):
    if not t:raise ValueError('price study mismatch')
def hashof(b):return hashlib.sha256(b).hexdigest()
def read(path,h):
    p=LAB/path
    need(p.resolve()==p and p.is_relative_to(LAB))
    b=p.read_bytes()
    need(hashof(b)==h)
    return json.loads(b)
def output(file,text):
    p=HERE/file
    b=text.encode()
    need(p.resolve()==p and p.parent==HERE)
    if not p.exists():
        with p.open('xb')as f:f.write(b)
    need(p.read_bytes()==b)
    return hashof(b)
def fetch(j,pins):
    q=f'{j:02d}'
    f,g,h,i=pins
    a=read('direct_hour/Summary-'+q+'.json',f)
    b=read('direct_hour/Verified-'+q+'.json',g)
    c=read('repeat_cost/Replay-'+q+'.json',h)
    d=read('teams/repeat_cost_audit/Check-'+q+'.json',i)
    need(len(a['inputs'])==2*j and len(a['per_start'])==4*j and a['scale']==10**11)
    need(a['pin']==b['method']=='768bc73582a6b9cd4a50e75e47f4c549fda359f83b7eb7dd2805ae33c123efab' and c['pin']=='cbd7073a938f1fbd3b1cabfca1d362ff78fd97c1d89c9d279ad34aa4babf5bb6')
    need(b['source']==c['parent']==d['source']==f and b['count']==4*j and c['proof']==d['source_verification']==g)
    need(d['replay']==h and d['blocks']==j==c['result']['blocks'] and d['accounts']==d['paired_paths']==48)
    need(c['result']['eligible_trades']==d['eligible_trades'])
    if j==10:
        early=fetch(5,FIRST)[0]
        need(a['inputs'][:10]==early['inputs'] and a['per_start'][:20]==early['per_start'])
    else:need(pins==FIRST)
    return a,c['result'],d
def rows(a,j):
    labels=('JUP','RAY','PYTH','WSOL')
    need(Counter((s['block'],s['asset']) for s in a['per_start'])==Counter((i,k)for i in range(j)for k in labels))
    for name,start,end in [('first_five',0,5)]+([('last_five',5,10),('all',0,10)]if j==10 else []):
        for group in ('three',*labels):
            v=[x for x in a['per_start']if start<=x['block']<end and (x['asset']in labels[:3]if group=='three'else x['asset']==group)]
            t=Counter(x['code']for x in v)
            obj=a['summary'][group][name]
            need(dict(t)==obj['tally'] and obj['intended']==len(v))
            complete=[x for x in v if x['code']in ('direct','bridge')]
            fail=', '.join(k.replace('_',' ')+' × '+str(n) for k,n in sorted(t.items())if k not in ('direct','bridge'))
            yield [name.replace('_',' '),group,len(v),t['direct'],t['bridge'],len(set(q['block']for q in complete)),fail or 'None']
def main(n,pins):
    need(n in (5,10))
    a,c,d=fetch(n,pins)
    t=list(rows(a,n))
    first=t[-5]
    running=first[3]+first[4]
    lines=['# Raydium · '+str(n)+' periods of price checks','',
    f'**{running} of {first[2]} target starts** had a complete three-price comparison at the specified pool or route. {first[5]} periods contributed one or more complete target comparisons. The final study includes the first five periods. Wrapped SOL is shown separately as a control.','',
    'A complete case requires a 62¢ price, a reverse price for the exact minimum token quantity, and a later price for that quantity one hour later. The two categories retain either the original single pool or both specified pools via wrapped SOL. “Buy other pool” means that at least one returned pool differed. “Start missing” means there was no initial observation. Neither supplies a return.','',
    '| Periods | Asset | Planned | Direct | Via SOL | Complete periods | First failures |',
    '|---|---|---:|---:|---:|---:|---|']
    for row in t:lines.append('| '+' | '.join(map(str,row))+' |')
    lines+=['','## Did reusing an account help?','',
       'Each line is an alternative use of the same $8. The single-asset paths and stress cases remain in the underlying files. The table compares the three target markets together at the reference costs. The last column subtracts the largest positive gross gain from the net change while retaining all costs. One deposit per asset means charging for opening an account only on first use.','',
       '| Account cost | Buys | Sells | Reuses | Unresolved | End value | Net change without largest gross gain |',
       '|---|---:|---:|---:|---|---:|---:|']
    def cash(k):
        if k is None:return 'Unknown'
        need(type(k)is int)
        return ('−' if k<0 else '')+f'${abs(k)/10**11:.6f}'
    for k,label in [('once','Once per asset'),('existing','Already present'),('always','Every purchase')]:
        v=c['plans']['three_reference']['competing'][k]
        pending=v['unresolved']
        final='Unknown'if pending else cash(v['closing'])
        trimmed='No completed sale' if not v['sold'] else 'Unknown' if pending else cash(v['without_best'])
        lines.append('| '+' | '.join(map(str,[label,v['bought'],v['sold'],v['reuses'],'Yes'if pending else'No',final,trimmed]))+' |')
    if c['eligible_trades']==0:
        need(all(not x['bought'] and not x['sold'] and not x['unresolved']for p in c['plans'].values()for x in p['competing'].values()))
        lines+=['','**No purchase qualified in any of the 48 accounts.** The $8 stayed in cash. An unchanged balance cannot measure the benefit of cheaper deposits or tell us what happened to the rejected markets.']
    s=f'{n:02d}'
    lines+=['','The price service cannot establish precise chain time or an executable offer. The active strategy requires a different target venue. No price observation can authorize a swap. Amounts are hypothetical.','',
            f'[Plan](Plan.md) · [Original price rules](../direct_hour/Plan.md) · [Time limits](../direct_hour/Timing.md) · [All starts](../direct_hour/Summary-{s}.json) · [Independent price check](../direct_hour/Verified-{s}.json) · [Account rules](../repeat_cost/Plan.md) · [All accounts](../repeat_cost/Replay-{s}.json) · [Independent replay](../teams/repeat_cost_audit/Check-{s}.json) · [Scope review](../teams/route_eligibility_review/README.md) · [Challenge](../teams/route_eligibility_review/critic/Review.md)','']
    digest=output('Five.md'if n==5 else 'README.md','\n'.join(lines))
    receipt=output('Receipt-'+s+'.json',json.dumps(dict(code=hashof(Path(__file__).read_bytes()),plan=hashof((HERE/'Plan.md').read_bytes()),sources=pins,periods=n,document=digest),indent=2,sort_keys=True)+'\n')
    print('verified',n,digest,receipt)
    print(first,'eligible',c['eligible_trades'],'audit fields',d['checked_public_fields'],d['checked_replay_fields'])
if __name__=='__main__':main(int(sys.argv[1]),sys.argv[2:]or FIRST)
