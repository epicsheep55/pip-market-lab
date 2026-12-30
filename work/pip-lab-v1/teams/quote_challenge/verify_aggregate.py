"""Read only pinned PIP-62 aggregate files and static design records. No scanner or app imports."""
import datetime as dt
import hashlib,json,re,sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]
DIR=LAB/'quote_lots'
START=int(dt.datetime(2026,12,28,1,30,tzinfo=dt.UTC).timestamp())
WINDOWS=[[START+7200*i,START+7200*(i+1)] for i in range(10)]
TIMES={'quarter':(900,1800),'late':(2700,3300)}
GROUPS={'approved','risk','quoted'}
VETO={'RUG_GUARD','MACRO_CHIEF'}
REQUIRED=VETO|set('DEV_WATCHER MIGRATION POSITION_SIZER LIQUIDITY_WARDEN SNIPER_EXEC EXIT_MANAGER'.split())
AGENTS=REQUIRED|set('WHALE_TRACKER X_SENTIMENT VOLUME_ANALYST TG_SCANNER'.split())
REASONS=set('anchor_history anchor_quote anchor_tie absent later_tie cycle later_history later_quote unordered scale_mismatch'.split())
PAIRS={'larger','same_outside','smaller_outside'}
SIGNS={s+'_'+r+'_'+k for s in ('same','smaller') for r in ('assumed','bound') for k in ('covers','unproven')}
GRADES=set('usable no_full_quote binding age amount units number impact invalid scale'.split())
EXCLUDE=set('duplicate other_roster reference_or_other invalid_evidence invalid_lookback incomplete_file_tail unreadable_line unlocated'.split())
SIZES={'missing','range','small','large'}
BINS={'within_other'}|{f'within_{n}' for n in range(42,81)}

def check(ok,reason):
    if not ok: raise ValueError(reason)

def keys(d,expected):
    check(type(d)==dict and set(d)==set(expected),'field inventory')

def natural(n):
    check(type(n)==int and 0<=n<=2_000_000_000,'nonnegative integer')
    return n

def counts(d,allowed,total=None):
    check(type(d)==dict and set(d)<=allowed,'unsupported category')
    n=sum(natural(v) for v in d.values())
    check(all(d.values()),'zero frequency category')
    check(total is None or total==n,'category sum')
    return n

def clock(d,n,lo,hi):
    keys(d,['count','minimum','maximum','seconds'])
    check(natural(d['count'])==n,'timing denominator')
    s=natural(d['seconds'])
    a,b=d['minimum'],d['maximum']
    if not n:
        check(a is b is None and s==0,'empty timing')
    else:
        check(lo<=natural(a)<=natural(b)<=hi,'time bounds')
        check((n-1)*a+b<=s<=(n-1)*b+a,'sum and extrema')

def group(g,q,scan):
    keys(q,['anchors','approved','history','negative','profiles','proposed','checks'])
    n=natural(q['anchors'])
    approved=natural(q['approved'])
    hist=natural(q['history'])
    check(n<=min(scan['pools'],scan['first_hour']) and approved<=min(n,scan['first_approved']),'anchor denominator')
    check(hist<=min(n,scan['history']) and n-hist<=scan['rows']-scan['history'],'history denominator')
    negative=q['negative']
    no=counts(negative,AGENTS)
    check(all(v<=n and (k not in REQUIRED or v<=n-approved) for k,v in negative.items()),'veto or refusal')
    check(no<=2*approved+(5 if g=='risk' else 12)*(n-approved),'refusal denominator')
    if g=='approved': check(approved==n,'stored approvals')
    if g=='risk': check(not any(negative.get(k) for k in VETO),'risk subset')
    observed=q['profiles']
    for profile in [observed,q['proposed']]:
        counts(profile,SIZES|BINS)
        check(sum(profile.get(k,0) for k in SIZES)==n,'size denominator')
        check(sum(profile.get(k,0) for k in BINS)==profile.get('range',0),'size bin total')
    check(all(k=='missing' or v<=q['proposed'].get(k,0) for k,v in observed.items()),'quote exceeds proposals')
    missing=observed.get('missing',0)
    check(n-missing<=scan['grades'].get('usable',0),'usable denominator')
    if g=='quoted': check(missing==0,'quoted missing')
    keys(q['checks'],TIMES)
    defects=[]
    # Each pool contributes at most one anchor and two disjoint sets of later records.
    seen,good,unpriced,clean,dirty=n,n-missing,missing,hist,n-hist
    for label,(lo,hi) in TIMES.items():
        z=q['checks'][label]
        keys(z,['attempts','counts','since_record','since_request'])
        check(natural(z['attempts'])==n,'attempt count')
        c=z['counts']
        counts(c,REASONS|PAIRS|SIGNS,n)
        h,m,t=[c.get('anchor_'+k,0) for k in ('history','quote','tie')]
        defects.append((h,m,t))
        check(h==n-hist and m<=missing<=h+m,'anchor defects')
        classified=sum(c.get(k,0) for k in SIGNS)
        usable=classified+sum(c.get(k,0) for k in PAIRS)
        check(classified<=observed.get('range',0) and usable<=n-missing,'budget and inventory denominators')
        seen+=n-h-m-t-c.get('absent',0)+c.get('later_tie',0)
        later_good=usable+c.get('scale_mismatch',0)+c.get('unordered',0)
        good+=later_good
        unpriced+=c.get('later_quote',0)
        clean+=later_good+c.get('later_quote',0)
        dirty+=c.get('later_history',0)
        a,b=z['since_record'],z['since_request']
        clock(a,usable,lo-60,hi)
        clock(b,usable,lo-60,hi+60)
        if usable:
            for field in ('minimum','maximum','seconds'):
                check(0<=b[field]-a[field]<=60*(usable if field=='seconds' else 1),'request clock relationship')
    check(defects[0]==defects[1],'anchor switched across delays')
    check(n+t<=scan['first_hour'] and seen+t<=scan['rows'],'distinct reviews')
    available=scan['grades'].get('usable',0)
    check(good<=available and unpriced<=scan['rows']-available,'distinct quote statuses')
    check(clean<=scan['history'] and dirty<=scan['rows']-scan['history'],'distinct history statuses')

def validate(out,combined=False):
    keys(out,['scan','groups'])
    s=out['scan']
    gap='max_period_gap' if combined else 'period_gap'
    fields={'rows','first_hour','pools','history','approved','first_approved'}
    keys(s,fields|{gap,'grades','excluded'})
    n=natural(s['rows'])
    check(all(natural(s[k])<=n for k in fields),'scan denominator')
    check(s['first_approved']<=min(s['first_hour'],s['approved']),'first approval counts')
    check(s['approved']-s['first_approved']<=n-s['first_hour'],'outside first hour')
    check(bool(s['pools'])==bool(n),'pool count')
    counts(s['grades'],GRADES,n)
    counts(s['excluded'],EXCLUDE)
    check(s['excluded'].get('duplicate',0)!=1,'isolated duplicate')
    check(1<=natural(s[gap])<=7200 and (n+1)*s[gap]>=7200,'absence bound')
    keys(out['groups'],GROUPS)
    for g,q in out['groups'].items(): group(g,q,s)
    p=out['groups']
    check(bool(p['approved']['anchors'])==bool(s['first_approved']),'approved population')
    check(p['approved']['anchors']<=p['risk']['anchors'],'approved must satisfy risk')
    for g in GROUPS:
        check(p[g]['approved']<=p['approved']['anchors'],'approved pool anchors')
        check(p[g]['anchors']-p[g]['profiles'].get('missing',0)<=p['quoted']['anchors'],'quoted pool anchors')

def combine(outcomes):
    if not outcomes: return None
    def add(parts):
        if all(type(v)==int for v in parts): return sum(parts)
        labels=set().union(*(set(p) for p in parts))
        if labels=={'count','minimum','maximum','seconds'}:
            observed=[v for v in parts if v['count']]
            return dict(count=sum(v['count'] for v in observed),seconds=sum(v['seconds'] for v in observed),
                        minimum=min((v['minimum'] for v in observed),default=None),
                        maximum=max((v['maximum'] for v in observed),default=None))
        return {k:add([p[k] for p in parts if k in p]) for k in labels}
    result=add(outcomes)
    del result['scan']['period_gap']
    result['scan']['max_period_gap']=max(v['scan']['period_gap'] for v in outcomes)
    validate(result,True)
    return result

def raw(path):
    check(path.resolve()==path and path.is_relative_to(LAB) and path.is_file() and 0<path.stat().st_size<=2_000_000,'static source')
    return path.read_bytes()

def sha(p):
    return hashlib.sha256(raw(p)).hexdigest()

def decode(buf):
    def unique(items):
        result=dict(items)
        check(len(result)==len(items),'duplicate field')
        return result
    value=json.loads(buf,object_pairs_hook=unique)
    encoded=(json.dumps(value,separators=(',',':'),sort_keys=True,ensure_ascii=True,allow_nan=False)+'\n').encode()
    check(encoded==buf,'noncanonical snapshot')
    return value

def verify(root,pin,name,digest):
    def pinned(label,expected):
        content=raw(root/label)
        check(hashlib.sha256(content).hexdigest()==expected,'snapshot digest')
        return decode(content)
    design=pinned('Design.json',pin)
    keys(design,['at','design'])
    check(type(design['at']) in (int,float) and 0<design['at']<START,'predeclaration')
    check(sha(LAB/'visits/review.py')=='537036f5ae567d443d16b5be98d037c5eeacdf67d9f7cfe86ab04aa96de4557d','voting source')
    check(sha(LAB/'teams/gate_causes/classifier.py')=='873b3dc391c6475bc34d3284b84644561d76b827486a7630d5423d6b70d659c1','gate source')
    expected=dict(parser='44630ae1539bac431bf395dc45a9111ef59cdc0df5d055e88014216af891814d',
                  validation='088d2799e3ac075ccaf1d4465e7e7daa80a309c9ac282b01bcd7c2b71bd6c785',clock=WINDOWS,
                  inputs={n:sha(DIR/n) for n in ('record.py','quantities.py','Plan.md','test.py')},guard=sha(LAB/'day/collect.py'))
    check(json.dumps(design['design'],sort_keys=True)==json.dumps(expected,sort_keys=True),'protocol sources')
    def pair(i,h):
        row=pinned('Pair-'+str(i)+'.json',h)
        keys(row,['index','pin','start','end','outcome'])
        check((natural(row['index']),row['pin'],natural(row['start']),natural(row['end']))==(i,pin,*WINDOWS[i]),'pair identity')
        validate(row['outcome'])
        return row['outcome']
    if re.fullmatch(r'Pair-[0-9]\.json',name):
        return pair(int(name[5]),digest)
    check(name in ('Total-5.json','Total-10.json'),'aggregate filename')
    total=pinned(name,digest)
    keys(total,['periods','recorded','ids','pin','missing','available'])
    n=int(name[6:-5])
    check(natural(total['periods'])==n and total['pin']==pin and type(total['ids'])==list and len(total['ids'])==n,'summary identity')
    missing=[]
    entries=[]
    for i,h in enumerate(total['ids']):
        if h=='missing':
            check(not (root/f'Pair-{i}.json').exists(),'missing period exists')
            missing.append(i)
        else:
            entries.append(pair(i,h))
    check(natural(total['recorded'])==len(entries) and type(total['missing'])==list
          and [natural(z) for z in total['missing']]==missing,'period inventory')
    if total['available'] is not None: validate(total['available'],True)
    check(total['available']==combine(entries),'aggregate recomputation')
    return total['available']

if __name__=='__main__':
    if len(sys.argv)!=4: raise SystemExit('verify_aggregate.py DESIGN_SHA256 Pair-0.json|Total-5.json|Total-10.json RESULT_SHA256')
    check(sys.version_info[:2]==(3,12),'Python 3.12 required')
    labels={f'Pair-{i}.json':end for i,(_,end) in enumerate(WINDOWS)}
    labels.update({f'Total-{i}.json':WINDOWS[i-1][1] for i in [5,10]})
    check(sys.argv[2] in labels and dt.datetime.now(dt.UTC).timestamp()>=labels[sys.argv[2]]+30,'unavailable release')
    result=verify(DIR,*sys.argv[1:])
    print('Verified aggregate',sys.argv[2],('no recorded windows' if result is None else result['scan']['rows']))

