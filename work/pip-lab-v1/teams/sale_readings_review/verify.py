"""PIP-92. Read only explicitly pinned public aggregates, never event data.
python -I -B -S verify.py one PIN INDEX SALE_SHA PAIR_SHA GAP_SHA
python -I -B -S verify.py total PIN TOTAL_SHA SALE_SHA,PAIR_SHA,GAP_SHA missing ...
Supply one triple or 'missing' per original period in order, exactly 5 or 10.
"""
import hashlib,json,re,sys
from pathlib import Path
from collections import Counter

LAB=Path(__file__).resolve().parents[2]
PAIR_PIN='879aa4bf47a07a83f8f741f82cf8515c5196b0ab00835b888089457368ee2b79'
GAP_PIN='2423ac4d69a7406e7dd991db7afeb9d8fec83e03ee1fe346a446b4d9f3c849ef'
START=1798421400
WINDOWS=('quarter','late')
VENUES=('direct','wrapped','other')
KEYS=('all',*VENUES,'quarter_first','quarter_all','late_first','late_all')
SCALARS='n skipped limited backup_seen limited_backup limited_no_sellers'.split()
LIMITS={'429','cooldown','local_limit'}
DETAIL={'no_fresh','sparse','sample','malformed','unknown'}
HIST=dict(fields=set('identity no_count zero invalid_count time_missing future inconsistent stale looks_current'.split()),
          primary=LIMITS|DETAIL|{'unavailable'},backup=DETAIL|{'not_reported'})
GAP_CAUSES=set('skipped_safety skipped_sale skipped_account skipped_chart deferred_votes verified_full quote_unavailable other_quote_issue unknown'.split())
NO_PRICE=set('anchor_history anchor_tie anchor_quote anchor_scale later_tie cycle later_history later_quote'.split())
GRADED=NO_PRICE|set('unordered later_scale larger smaller sale_time exact'.split())

def require(x,why='invalid aggregate'):
    if not x:raise ValueError(why)
def count(x):
    require(type(x) is int and 0<=x<=2_000_000_000,'count must be a bounded integer')
    return x
def digest(x):
    require(type(x) is str and re.fullmatch('[0-9a-f]{64}',x),'invalid digest')
    return x
def exact(o,keys):
    require(type(o) is dict and set(o)==set(keys),'wrong keys')
def hist(h,allowed=None):
    require(type(h) is dict and all(type(k) is str for k in h),'invalid histogram')
    require(allowed is None or set(h)<=allowed,'unknown histogram code')
    require(all(count(n)>0 for n in h.values()),'expected sparse positive counts')
    return sum(h.values())
def encode(o):
    return json.dumps(o,ensure_ascii=True,allow_nan=False,sort_keys=True,separators=(',',':')).encode()
def unique(rows):
    o=dict(rows)
    require(len(o)==len(rows),'duplicate field')
    return o
def reject(_):
    raise ValueError('noninteger aggregate')
def packet(raw,pin):
    require(type(raw) is bytes and len(raw)<=2_000_000,'invalid aggregate envelope')
    require(hashlib.sha256(raw).hexdigest()==digest(pin),'published bytes changed')
    return json.loads(raw.decode('utf-8'),object_pairs_hook=unique,parse_float=reject,parse_constant=reject)

def vector(g):
    # Include the complements of published intersections. Comparing only their
    # positive counts can miss an impossible nested subgroup.
    exact(g,[*SCALARS,*HIST])
    n,s,L,B,I,J=(count(g[k]) for k in SCALARS)
    out=Counter({k:g[k] for k in SCALARS})
    for k,allowed in HIST.items():
        require(hist(g[k],allowed)==s,'histogram denominator')
        out.update({(k,label):v for label,v in g[k].items()})
    p=Counter(g['primary'])
    f=Counter(g['fields'])
    m=f['zero']+f['no_count']
    require(L==sum(p[k] for k in LIMITS) and B==s-g['backup'].get('not_reported',0),'derived count')
    out['non_skipped']=n-s
    for prefix,both,right in [('backup',I,B),('no_sellers',J,m)]:
        for cell,x in enumerate([both,L-both,right-both,s-L-right+both]):
            out[prefix,cell]=x
    out['unavailable_without_backup']=p['unavailable']-(B-I)
    require(all(v>=0 for v in out.values()),'impossible joint margins')
    return out

def groups(g):
    exact(g,KEYS)
    v={k:vector(g[k]) for k in KEYS}
    require(v['all']==sum((v[k] for k in VENUES),Counter()),'venue partition')
    require(not v['direct']['backup_seen'] and not v['other']['backup_seen'],'backup outside eligible cohort')
    for k in WINDOWS:
        require(v[k+'_first']<=v[k+'_all'],'first review is outside visits')
    require(v['quarter_all']+v['late_all']<=v['all'],'disjoint visits exceed cohort')
    return v

def period(index,pin,proof,raw):
    require(count(index)<10 and len(proof)==len(raw)==3)
    sale,pair,gap=(packet(b,h) for b,h in zip(raw,proof,strict=True))
    exact(sale,'pin index pair gap groups'.split())
    exact(pair,'pin index start end outcome'.split())
    exact(gap,'pin index source groups'.split())
    require(all(count(x['index'])==index for x in (sale,pair,gap)),'period substitution')
    require(sale['pin']==digest(pin) and pair['pin']==PAIR_PIN and gap['pin']==GAP_PIN,'design mismatch')
    require(sale['pair']==gap['source']==proof[1] and sale['gap']==proof[2],'chain mismatch')
    start=START+7200*index
    require(count(pair['start'])==start and count(pair['end'])==start+7200,'clock substitution')
    g=sale['groups']
    v=groups(g)
    out=pair['outcome']
    scan=out['scan']
    n=count(scan['rows'])
    require(n==v['all']['n']==hist(scan['grades']),'review denominator')
    require(v['all']['skipped']<=scan['grades'].get('no_full_quote',0),'sale skips require a missing quote')
    a=out['groups']['approved']
    anchors=count(a['anchors'])
    require(anchors<=count(scan['first_approved'])<=count(scan['first_hour'])<=n)
    require(anchors<=count(scan['pools'])<=n)
    require(anchors+sum(v[t+'_all']['n'] for t in WINDOWS)<=n,'visits counted as anchors')
    exact(gap['groups']['approved'],WINDOWS)
    for k in WINDOWS:
        z=gap['groups']['approved'][k]
        chk=a['checks'][k]
        require(hist(z['original'])==count(z['n'])==count(chk['attempts'])==anchors,'anchor mismatch')
        require(encode(z['original'])==encode(chk['counts']),'original grades changed')
        first,allv=v[k+'_first'],v[k+'_all']
        missing=z['missing']
        require(first['n']==hist(missing,GAP_CAUSES)==z['original'].get('later_quote',0),'first gap denominator')
        require(first['skipped']==missing.get('skipped_sale',0),'first sale count mismatch')
        visits=z['visits']
        require(allv['n']==hist(visits,GRADED),'visit count mismatch')
        require(allv['skipped']<=sum(visits.get(label,0)for label in NO_PRICE),'visit grade incompatible')
    return g

def combine(rows):
    if not rows:return None
    result={}
    for k in KEYS:
        merged={name:sum(r[k][name] for r in rows) for name in SCALARS}
        for name in HIST:
            labels=set().union(*(r[k][name] for r in rows))
            merged[name]={x:sum(r[k][name].get(x,0) for r in rows) for x in labels}
        result[k]=merged
    groups(result)
    return result
def aggregate(pin,proof,raw,items):
    total=packet(raw,proof)
    exact(total,'pin inputs n missing early fresh'.split())
    require(count(total['n'])==len(items) and len(items) in (5,10),'total length')
    refs=[];missing=[];early=[];fresh=[]
    for i,item in enumerate(items):
        if item is None:
            missing.append(i)
            refs.append('missing')
        else:
            pins,parts=item
            g=period(i,pin,pins,parts)
            refs.append(pins[0])
            (early if i<2 else fresh).append(g)
    want=dict(pin=digest(pin),inputs=refs,n=len(items),missing=missing,early=combine(early),fresh=combine(fresh))
    require(encode(want)==encode(total),'split, counts or source order mismatch')
    return {'periods':len(items),'missing':missing,'early_verified':len(early),'fresh_verified':len(fresh)}
def read(path,pin):
    digest(pin)
    require(path.resolve()==path and path.is_file() and path.stat().st_size<=2_000_000,'unsafe or absent aggregate')
    return path.read_bytes()
def approved(i,pins):
    require(count(i)<10 and len(pins)==3)
    paths=(LAB/'sale_readings'/f'Sale-{i}.json',LAB/'quote_lots'/f'Pair-{i}.json',LAB/'quote_gaps'/f'Gap-{i}.json')
    return pins,tuple(read(path,h) for path,h in zip(paths,pins,strict=True))
def cli(args):
    if args[0]=='one':
        _,pin,i,*pins=args
        require(re.fullmatch('[0-9]',i))
        g=period(int(i),pin,*approved(int(i),pins))
        return dict(index=int(i),rows=g['all']['n'],skipped=g['all']['skipped'])
    require(args[0]=='total')
    _,pin,total,*spec=args
    require(len(spec) in (5,10))
    digest(pin)
    raw=read(LAB/'sale_readings'/f'Total-{len(spec)}.json',total)
    items=[]
    for i,t in enumerate(spec):
        if t=='missing':
            p=LAB/'sale_readings'/f'Sale-{i}.json'
            require(p==p.resolve() and not p.exists() and not p.is_symlink(),'unapproved omission')
            items.append(None)
        else:items.append(approved(i,t.split(',')))
    return aggregate(pin,total,raw,items)
if __name__=='__main__':
    try:
        require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
        print(json.dumps(cli(sys.argv[1:]),sort_keys=True))
    except (ValueError,IndexError,KeyError,TypeError,OverflowError,OSError,RecursionError):
        raise SystemExit('Evidence failed validation or arguments were incomplete.') from None
