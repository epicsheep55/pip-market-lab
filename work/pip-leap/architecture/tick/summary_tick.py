"""Preregistered coverage, price sensitivities and outcome summaries. Records remain separate from execution."""
from ballot_tick import *
import gzip,hashlib,re
from pathlib import Path
RESULTS=DIR/'results'
ANHASH='5db183895b09538889b94c4e2e0764230d1ee70574f01e873373af7ea1dcfd86'
FIELDS=('down','up','both','neither','ambiguous','unsupported')
def read_result(n):
    check(1<=n<=N and time.time()>START+(n-1)*FREQ+1175,'too early')
    check(confirm()==ANHASH)
    p=RESULTS/f'readings-{n:02d}.json.gz';check(p.resolve()==p)
    raw=p.read_bytes();z=local.uns(gzip.decompress(raw))
    check(z['n']==n and z['code']==ANHASH)
    allowed={name(k,i).name for t,k,i in grid()if t<=START+(n-1)*FREQ+(1150 if k=='local'else 0)}
    check(len(z['source'])==len(allowed)and {x[0]for x in z['source']}==allowed)
    for k,h in z['source']:
        fp=ROOT/k
        if h is None:check(not fp.exists())
        else:check(fp.resolve()==fp and digest(fp.read_bytes())==h,k)
    return z,digest(raw)
def avg(v):
    v=list(v);return math.fsum(v)/len(v)if v else None
def div(n,d):return n/d if d else None
def status(r,m='linked',strict=False):
    if not r['eligible']:return 'unsupported'
    v=r['case'][m]
    if len(v['directional'])!=1 or strict and len(v['paths'])>1:return 'ambiguous'
    down,up=v['directional'][0]
    return 'both'if down and up else'down'if down else'up'if up else'neither'
def classid(r,m='linked'):
    k=status(r,m)
    return 'stable'if k=='neither'else'sensitive'if k in FIELDS[:3]else k
def score(r):
    if 'yes'not in r:return 'incomplete'
    if r['passed']:return 'flags'
    if not r['vetoes']and r['yes']==9:return 'nines'
    return 'other'
def summarize(cnt):
    n=sum(cnt.values());m=sum(cnt[k]for k in FIELDS[:3]);k=m+cnt['neither']
    return dict(total=n,supported=n-cnt['unsupported'],resolved=k,changed=m,fraction=div(m,k),
                lower=div(m,n),upper=div(m+n-k,n),states={s:cnt[s]for s in FIELDS})
def view(rows,m,slots,strict=False):
    by=defaultdict(Counter);changed=Counter();possible=Counter();flags=Counter()
    minimum=maximum=cmax=delta=hits=0
    for r in rows:
        by[r['slot']][status(r,m,strict)]+=1
        if not r['eligible']:continue
        alt=r['case'][m];mask=r['mask'];possible.update(alt['changed'])
        paths=alt['paths']
        moved=[{k for u in pair for k,a,b in zip(panel.AGENTS,mask,u)if a!=b}for pair in paths]
        check(set.union(*moved)==set(alt['changed']))
        changed.update(set.intersection(*moved))
        minimum+=all(moved);maximum+=any(moved);cmax=max(cmax,alt['changes_max'])
        delta=max(delta,alt['lost'],alt['gained'])
        hits+=any(len(z)>=2 for z in moved)
        flags.update([alt['flip']])
    detail={str(j):summarize(by[j])for j in slots}
    out=summarize(sum(by.values(),Counter()))
    check(out['total']==len(rows))
    out.update(assets=len(set(r['base']for r in rows)),symbols=len(set(r['symbol']for r in rows)),
        times=sum(bool(z['total'])for z in detail.values()),resolved_times=sum(bool(z['resolved'])for z in detail.values()),
        equal_time=avg(z['fraction']for z in detail.values()if z['fraction']is not None),
        by_slot=detail,any_vote_change_min=minimum,any_vote_change_max=maximum,multi_across_directions=hits,
        largest_vote_shift=cmax,largest_score_change=delta,lower_flips=flags['always'],
        upper_flips=len(rows)-flags['never'],certain_votes=dict(changed),possible_votes=dict(possible))
    return out
def prices(rows):
    def measure(group):
        buckets=defaultdict(list)
        for r in group:
            if r.get('later')is not None:buckets[r['slot']].append(r)
        marks=[x['later']for v in buckets.values()for x in v]
        return dict(count=len(group),paired=len(marks),missing=len(group)-len(marks),starts=len(buckets),
              gross=avg(avg(r['later']['gross']for r in v)for v in buckets.values()),
              net=avg(avg(r['later']['net']for r in v)for v in buckets.values()),
              gross_positive=sum(v['gross']>0 for v in marks),net_positive=sum(v['net']>0 for v in marks),
              no_minimum=sum(r['minimum']is None for r in group),
              within=sum(r['minimum']is not None and r['minimum']<=.82 for r in group),
              above=sum(r['minimum']is not None and r['minimum']>.82 for r in group))
    return {'overall':measure(rows)}|{k:measure([r for r in rows if classid(r)==k])for k in ('sensitive','stable','ambiguous','unsupported')}
def aggregate(z):
    rows=z['rows'];n=z['n'];slots=list(range(n))
    good=[j for j in slots if z['slots'][str(j)]['status']=='ready']
    check(len(rows)==len(set((r['base'],r['slot'])for r in rows)))
    check(all(r['slot']in good for r in rows))
    for r in rows:
        if 'mask'in r:
            check(len(r['mask'])==12 and r['mask'].count('1')==r['yes'] and (r['mask'].startswith('11')and r['yes']>=10)==r['passed'])
    check(all(sum(x['slot']==j for x in rows)==z['slots'][str(j)]['counts']['selected']for j in good))
    ready=[r for r in rows if score(r)!='incomplete']
    samples={k:[r for r in ready if score(r)==k]for k in ('flags','nines','other')}
    v=samples['flags']
    for y in (10,11,12):samples['yes'+str(y)]=[r for r in v if r['yes']==y]
    for d in (0,1,2):samples['in_book'+str(d)]=[r for r in v if r.get('case',{}).get('in_book')==d]
    changed={k:{m:view(rs,m,slots)for m in METHODS}for k,rs in samples.items()}
    return dict(n=n,slots=z['slots'],observed=good,receipts=z['receipts'],rows=len(rows),complete=len(ready),
               vetoed=sum(bool(r['vetoes'])for r in ready),eligible=sum(x['eligible']for x in ready),
               incomplete=dict(Counter(x['excluded']for x in rows if 'yes'not in x)),
               exclusion=dict(Counter(x['excluded']for x in ready if not x['eligible'])),
               flag_exclusions=dict(Counter(x['excluded']for x in v if not x['eligible'])),
               cohorts=changed,all_complete=view(ready,'linked',slots),strict=view(v,'linked',slots,True),
               one_tick_books=sum(x['case']['one_tick_spread']for x in v if x['eligible']),
               price={k:prices(samples[k])for k in ('flags','nines')})
def retain(p,b):
    if p.exists():check(p.resolve()==p and p.read_bytes()==b,p.name+' changed')
    else:record(p,b)
def record_result(n):
    z,h=read_result(n);d=aggregate(z)
    out=d|dict(raw_sha256=h,analysis=z['code'],summary_hash=digest(Path(__file__).read_bytes()))
    dest=RESULTS/f'Summary-{n:02d}.json'
    retain(dest,J(out))
    print('sha',digest(dest.read_bytes()),'slots',len(d['observed']),'tested',d['eligible'],'complete',d['complete'],'total',d['rows'])
    for k in ['flags','yes10','yes11','yes12','nines']:
        s=d['cohorts'][k]['linked']
        print(k,*[s[j]for j in ['total','supported','resolved','changed','times','symbols','any_vote_change_min','largest_score_change']])
    print(d['price']['flags']['overall'])
if __name__=='__main__':
    record_result(int(sys.argv[1]))
