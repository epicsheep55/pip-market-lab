"""Validate the four plans and the small public release files. No API imports."""
from pathlib import Path
from hashlib import sha256
import json,sys,re
import prices,ranking,revisit

HERE=Path(__file__).resolve().parent
if (HERE/'audit.py').is_file():
    import audit as period
else:
    sys.path.insert(0,str(HERE.parent/'separate'))
    import audit as period
from prices import ok
DIRS={
    'Quotes':('small_quotes','Freeze','910c60da8c8c0c9bc42bbea275cfe8f4210da4f286a6b785fb04c098cbc02769'),
    'Timing':('delay','Design','7e6e8409db39d4d1c8c09edc020ad58218a14a8ec49a08f32124dca7d541b986'),
    'Wait':('wait_prices','Rules','621758d25955bb3f635bc3d3f069bf14b3634b44a56c0399f2f7f85565c3cc91'),
    'Four':('separate','Frozen','f3ec3b4fc965c564f2d1239261a92e4dbedab44a5c1552138df9f090d564919e')
}
def sha(b):return sha256(b).hexdigest()
def dump(item):return json.dumps(item,ensure_ascii=True,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def unique(seq):
    d=dict(seq)
    ok(len(d)==len(seq),'duplicate')
    return d
def load(b):
    x=json.loads(b,object_pairs_hook=unique,parse_constant=lambda v:ok(False,'number'))
    ok(dump(x)==b,'non-canonical JSON')
    return x
def read(p):
    ok(p.resolve()==p and p.is_file() and not p.is_symlink() and p.stat().st_size<=3200000,'file')
    return p.read_bytes()
def check(files,full=True):
    for k,(_,_,pin)in DIRS.items():
        seal=files[k+'-plan.json']
        ok(sha(seal)==pin,'wrong plan')
        ok(sha(files[k+'.md'])==load(seal)['terms']['files']['Plan.md'],'protocol mismatch')
    q=load(files['Quotes.json'])
    d=load(files['Timing.json'])
    w=load(files['Wait.json'])
    for label,doc in [('Quotes',q),('Timing',d),('Wait',w)]:
        ok(doc['pin']==DIRS[label][-1],'release version')
    n=ranking.audit(d);m=prices.audit(q)
    if q['public'] is not None:
        ok(n==m and q['public']==sha(files['Timing.json']),'reference')
    else:ok(q['summary']['public_known']==0,'unavailable source')
    for j,row in enumerate(q['rows']):
        x=d['study']['rows']['related'][j]
        if x['chosen']==row['asset'] and 'decision_pass'in x:
            pub=row['public']
            if pub['decision']:
                ok(pub['decision']['yes']==x['decision_yes'] and pub['decision']['passed']==x['decision_pass'])
            if pub['both'] is not None and x['durable'] is not None:
                ok(pub['both']==x['durable'],'same signal')
    parts=[]
    for i in range(1,len(w['sources'])+1):
        digest=w['sources'][f'measure-{i}.json']
        if digest:
            b=files[f'Wait-{i}.json']
            ok(sha(b)==digest,'block changed')
            x=load(b)
            ok(x['pin']==w['pin'] and x['block']==i)
        else:x=dict(block=i,complete=False,checks=0,examples=[])
        parts.append(x)
    a=revisit.audit(w,parts)
    hashes=[];previous=None
    for i in range(1,5):
        k=f'Period-{i}.json'
        if k not in files:break
        blob=files[k]
        r=period.check(blob)
        ok(r['through']==i and r['previous']==hashes)
        if previous:
            ok(r['records'][:-1]==previous['records'] and r['sources'][:-1]==previous['sources'],'earlier data')
        previous=r;hashes.append(sha(blob))
    ok(previous is not None,'no four-hour data')
    if full:ok((n,m,a,len(hashes))==(12,12,6,4),'not closed')
    return dict(quotes=q,timing=d,waiting=w,parts=parts,hours=previous)
FEE_PROOF='87bcc8c4595f2f993f5ac4d49e7e6679f3daf93640aaa74aea262a71efe6c4cf'
def charge_receipt(files):
    p=files['Charge-protocol.json']
    ok(sha(p)==FEE_PROOF,'fee version')
    a=load(p)
    ok(a['base']==DIRS['Quotes'][2] and 0<a['at']<1798398000)
    for k,v in a['files'].items():ok(sha(files[k])==v,'charge proof files')
    ok(sha(files['fee_limits.py'])==sha(read(HERE/'fee_limits.py')))
    from fee_limits import aggregate
    q=load(files['Quotes.json'])
    doc=files['Fee-results.json']
    ok(dump(aggregate(q['rows']))==doc,'charge results')
    return load(doc)
def proof():
    expected=load(read(HERE/'Hashes.json'))
    ok(type(expected) is dict and 1<=len(expected)<=48)
    ok(all(re.fullmatch(r'[A-Za-z0-9_-]{1,48}\.(json|md|py)',k)for k in expected),'filename')
    files={k:read(HERE/k)for k in expected}
    ok(expected=={k:sha(v)for k,v in files.items()},'file checksum')
    z=check(files)
    receipts=charge_receipt(files)
    print('Fixed cost study',receipts['later']['n'],'later prices and',receipts['checked']['n'],'paired cases within the opening limits.')
    print('Four fixed plans verified.',len(files),'files')
    print('Public price comparisons',z['quotes']['summary']['complete'],'of 12. Complete scan blocks',z['waiting']['study']['complete'],'of 6.')
    print('Spaced periods with three sale times',z['hours']['summary']['results'][0]['n'],'of 4.')
    print('Saved research only. No order or profit confirmed.')
if __name__=='__main__':proof()
