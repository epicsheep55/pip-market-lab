"""Connect prior independent checks to aggregate tables, without reading the original scanner."""
from collections import Counter
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import sys, json, re

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
PINS=('879aa4bf47a07a83f8f741f82cf8515c5196b0ab00835b888089457368ee2b79',
 '2423ac4d69a7406e7dd991db7afeb9d8fec83e03ee1fe346a446b4d9f3c849ef',
 '0c3f05cb97474b5b3ea3bd6b2624b670eca38cae7f919cf6021ce0605d68a1c0',
 'b6e34aa74d2adcc1b8ad3a3cf43021393c54f9ef81d9c01c8d56fd57a83d1f5e')
SOURCES={}
def must(b):
    if not b:raise ValueError('inconsistent follow-up evidence')
def get(name,pin):
    p=ROOT/name
    must(not p.is_symlink() and p.resolve().is_relative_to(ROOT))
    b=p.read_bytes()
    h=sha256(b).hexdigest()
    must(h==pin)
    SOURCES[name]=h
    return json.loads(b)
def fixed(name,text):
    p=HERE/name
    b=text.encode('utf8')
    must(p.parent==HERE and not p.is_symlink())
    if not p.exists():
        with p.open('xb') as f:f.write(b)
    must(p.read_bytes()==b)
    return sha256(b).hexdigest()
def table(head,rows):
    must(all(len(x)==len(head) for x in rows))
    def line(r):return '| '+' | '.join(map(str,r))+' |'
    return '\n'.join([line(head),line(['---']*len(head)),*map(line,rows)])
def labels(d):
    return ', '.join(f'{k.replace("_"," ")} {v}' for k,v in sorted(d.items()) if v) or '—'
def time(ts):
    return datetime.fromtimestamp(ts,timezone.utc).strftime('%H:%M')
def all_counts(parts):
    return dict(sum(map(Counter,parts),Counter()))
def decisions(n,digest):
    k=n-2
    target=f'strong_return/Summary-{k}.json'
    s=get(target,digest)
    fn=f'strong_return/Verified-{k}.json'
    proof=get(fn,sha256((ROOT/fn).read_bytes()).hexdigest())
    must(s['pin']==proof['method']==PINS[3] and proof['expected']==k and digest==proof['sha256'])
    must(proof['periods']==list(range(5,5+k)) and proof['missing']==s['data']['missing']==[])
    windows=s['data']['windows']
    must(len(windows)==len(s['parts'])==len(s['day'])==k)
    must(proof['sources']==[h+'/'+d for h,d in zip(s['parts'],s['day'])])
    sums=s['data']['arithmetic_sums']
    out=[]
    for i,r in enumerate(windows,5):
        p=get(f'strong_return/Period-{i}.json',s['parts'][i-5])
        must(r['i']==p['period']==i and p['pin']==PINS[3] and p['day']==s['day'][i-5])
        get(f'day/reviews-{i:02}.json',p['day'])
        a,b,c=r['before'],r['focus'],r['extra']
        must(a['starts']==r['shared']+r['displaced'] and b['starts']==r['shared']+c['starts'])
        out.append([f'{5+(i-5)*2:02}:30',r['eligible'],r['potential'],a['starts'],b['starts'],c['starts'],r['displaced'],b['first'],b['strict'],b['approval'],b['any_approval']])
    for key,field in [('before','original'),('focus','strong'),('extra','added')]:
        must(Counter(sums[field])==Counter(all_counts(w[key] for w in windows)))
    for key in ('eligible','potential','shared','displaced'):
        must(sums[key]==sum(w[key] for w in windows))
    focal=sums['strong']
    rows=[[title]+[sums[j][g] for j in ('original','strong','added')] for title,g in [
        ('Starts','starts'),('Any waiting response','wait'),('All three waiting','wait3'),('Returned in 20 minutes','returning'),
        ('First price in time','first'),('Two steps using the first price','strict'),('Two steps allowing a later first price','any'),
        ('Three history votes agree at step two','history'),('Other seven agree at step two','other'),('At least one risk objection at step two','veto'),
        ('Mandatory pattern at step two','pattern'),('Actual approval at step two','approval'),('Approval elsewhere only','other_approval'),
        ('Any approval during follow-up','any_approval')]]
    return f"""## A second chance for stronger reviews

On {sums['eligible']:,} eligible reviews, {sums['potential']} met the initial conditions. When earlier low scores could use a pool’s 20-minute slot, {sums['original']['starts']} strong starts remained. Reserving that slot for the first strong unapproved review yielded {focal['starts']}. The two rules shared {sums['shared']} starts. This changes the measurement only. No review received extra votes or a new price.

{table(['UTC start','Eligible','Strong','Original','Reserved','Added','Displaced','First price','Two steps','Approved at step two','Approved anytime'],out)}

The first 100 minutes of each two-hour interval could start a clock. A strong review had seven or more YES votes and every mandatory approval except possibly holder stability, with no recorded approval. A step needs a later review, a later cycle and a new price time 5–10 minutes after the preceding one. The strict path always uses the earliest qualifying first price. An approval elsewhere cannot repair an incomplete path.

{table(['Observation','Original','Reserved','Added only'],rows)}

[Selection](../strong_return/Plan.md) · [Period records](../{target}) · [Independent timing check](../{fn}) · [Method review](../teams/strong_return_review/README.md)
"""

def compare(n,pins):
    first,second,third=(f'{d}/Total-{n}.json' for d in ('quote_lots','quote_gaps','sale_readings'))
    a,b,c=(get(f,h) for f,h in zip((first,second,third),pins))
    must(tuple(o['pin'] for o in (a,b,c))==PINS[:3])
    must(a['periods']==a['recorded']==b['n']==c['n']==n and a['missing']==b['missing']==c['missing']==[])
    p=a['available']
    names={'approved':'Approved','risk':'Both risks and 7+ votes','quoted':'First priced'}
    delays={'quarter':'15–30','late':'45–55'}
    by_interval=[]
    bands=[]
    exact=0
    exposure=[]
    series=[]
    groups=[]
    for i in range(n):
        price=get(f'quote_lots/Pair-{i}.json',a['ids'][i])
        gap=get(f'quote_gaps/Gap-{i}.json',b['inputs'][i])
        sale=get(f'sale_readings/Sale-{i}.json',c['inputs'][i])
        must(price['index']==gap['index']==sale['index']==i)
        must(a['ids'][i]==gap['source']==sale['pair'] and b['inputs'][i]==sale['gap'])
        s=price['outcome']['scan']
        gs=price['outcome']['groups']
        opportunities=gap['groups']
        notes=sale['groups']
        must(s['rows']==notes['all']['n']==sum(notes[g]['n']for g in ('wrapped','direct','other')))
        all_exact=[]
        for name in names:
            for h in delays:
                v=opportunities[name][h]
                must(v['n']==gs[name]['anchors'] and Counter(v['original'])==Counter(gs[name]['checks'][h]['counts']))
                must(sum(v['first'].values())==sum(v['availability'].values())==v['n'])
                if name=='approved':
                    must(notes[h+'_first']['skipped']==v['missing'].get('skipped_sale',0))
                    all_exact.append(v['first'].get('exact',0))
        by_interval.append([time(price['start']),s['rows'],s['approved'],s['first_approved']]+
            [gs[k]['anchors'] for k in names]+all_exact+[notes['all']['skipped'],notes['all']['limited']])
        series.append((gs,opportunities,notes))
    scan=p['scan']
    must(sum(r[1] for r in by_interval)==scan['rows'])
    for key,group in names.items():
        groupstat=p['groups'][key]
        sizes=groupstat['profiles']
        must(sum(sizes.get(k,0)for k in ('small','range','large','missing'))==groupstat['anchors'])
        groups.append([group,groupstat['anchors'],sizes.get('within_42',0),sizes.get('within_62',0),sizes.get('large',0),sizes.get('missing',0)])
        for delay,label in delays.items():
            check=groupstat['checks'][delay]
            bids=[y[key][delay]for _,y,_ in series]
            must(sum(q['n'] for q in bids)==check['attempts'] and Counter(all_counts(z['original'] for z in bids))==Counter(check['counts']))
            for kind,idx in [('early',bids[:2]),('fresh',bids[2:])]:
                sub=b[kind][key][delay]
                must(sub['n']==sum(q['n']for q in idx) and sub['rescued']==sum(q['rescued']for q in idx))
                for g in ('availability','visits','first','original','missing'):
                    must(Counter(sub[g])==Counter(all_counts(z[g]for z in idx)))
                reach=sub['availability']
                exact+=reach.get('first',0)+reach.get('later_only',0)
                bands.append([kind.title(),group,label,sub['n'],labels(sub['first']),labels(sub['missing']),reach.get('first',0),reach.get('later_only',0),labels(sub['visits'])])
    for kind,seq in [('early',series[:2]),('fresh',series[2:])]:
        for name in ('all','wrapped','direct','other','quarter_first','late_first','quarter_all','late_all'):
            v=c[kind][name]
            bins=[t[name] for _,_,t in seq]
            for k in ('n','skipped','limited','limited_no_sellers','limited_backup','backup_seen'):
                must(v[k]==sum(d[k] for d in bins))
            for k in ('primary','backup','fields'):
                must(Counter(v[k])==Counter(all_counts(d[k]for d in bins)))
            must(sum(v['fields'].values())==sum(v['primary'].values())==sum(v['backup'].values())==v['skipped'])
            exposure.append([kind.title(),name.replace('quarter','15–30 min').replace('late','45–55 min').replace('_',' '),v['n'],v['skipped'],v['limited'],v['limited_no_sellers'],v['backup_seen'],labels(v['primary']),labels(v['fields']),labels(v['backup'])])
    fresh=c['fresh']['all']
    start=p['groups']['approved']['anchors']
    outcome='No delay or group yielded a verified matching quantity, including the search through all later visits.' if exact==0 else 'At least one delay yielded a matching quantity. See each comparison separately before interpreting proceeds.'
    result=f"""## Did a later quote describe the same purchase?

There were {scan['approved']} approvals in {scan['rows']:,} recorded reviews. The study considered only the first hour of each period for starts. Of {scan['first_approved']} approvals in those hours, {start} were the first approval of that pool in its period. {outcome} No real purchase or sale follows from these records.

{table(['UTC start','Reviews','Approvals','First hour approvals','Approved starts','Risk starts','Priced starts','Approved exact 15–30','Approved exact 45–55','Skipped for sale evidence','With limit note'],by_interval)}

{table(['Group','Starts','42¢','62¢','Over 80¢','No usable price'],groups)}

Approved, risk and priced are overlapping groups. The risk group requires both veto approvals and at least seven YES votes. A priced start can have a rejected vote. Each group takes the first qualifying review per pool in the first hour. The amount table shows the recorded purchase principal on usable public quotes. Other in-range amounts are possible. The approved group is the main test. A saved price is never an instruction to buy.

### Why the prices failed to match

{table(['Part','Group','Minutes','Starts','First result','Missing quote detail','Exact first','Exact later only','All visits'],bands)}

“Early” contains the first two periods that had already started when the explanations were fixed. “Fresh” contains the next {n-2}. The two windows in minutes have inclusive endpoints. The first result uses the first same-pool review only. An absent review differs from a visit without a usable quote. A smaller or larger quantity cannot price the original holding. The last columns show a diagnostic search within exactly the same delay. It cannot overwrite the first result. Multiple visits can concern one start.

### What the scanner recorded about missing independent sales

In the later {n-2} periods, {fresh['skipped']:,} of {fresh['n']:,} reviews carried a sale-evidence refusal. Among those, {fresh['limited']:,} had a limit or cooldown note. The note records the source's state. It cannot establish why the sale check failed, how many requests were made or whether a position could actually be sold.

{table(['Part','View','Reviews','Skipped','Limits','Limit and no seller','Backup seen','Primary notes','Retained fields','Backup notes'],exposure)}

The first rows for the two delays concern an approved start whose first return lacked a quote. The all-visit rows can include the same review again. Wrapped refers to wrapped SOL on PumpSwap, direct to USDC on PumpSwap. A sparse backup sample cannot prove the absence of a seller. No inference about buying or selling is justified when no matching quote was saved.

[Selection and costs](../quote_lots/Plan.md) · [Primary amounts](../{first}) · [Coverage rules](../quote_gaps/Plan.md) · [Gaps](../{second}) · [Sale evidence rules](../sale_readings/Plan.md) · [Counts](../{third})

[Independent quantity review](../teams/quote_challenge/README.md) · [Coverage review](../teams/gap_coverage_review/Review.md) · [Sale evidence review](../teams/sale_readings_review/README.md)
"""
    print(scan['rows'],scan['approved'],scan['first_approved'],start,'any exact',exact,'fresh',fresh['n'],fresh['skipped'],fresh['limited'])
    return result

if __name__=='__main__':
    must(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    n=int(sys.argv[1])
    pins=sys.argv[2:]
    must(n in (5,10) and len(pins)==4 and all(re.fullmatch('[a-f0-9]{64}',v) for v in pins))
    # Strong and quote windows both end at 21:30 for the final release. Their interim cuts differ.
    k=8 if n==10 else 4
    extra=decisions(k+2,pins[-1])
    primary=compare(n,pins[:3])
    title='Final check' if n==10 else 'Earlier cuts'
    name='README.md' if n==10 else 'Earlier.md'
    intro=f"# {title} | Did later prices support a decision?\n\n28 December 2026 UTC · Saved public evidence only. No trade records or wallet balances are read here.\n\nThe quote check covers {n} separate two-hour periods from 01:30 UTC. The timing comparison uses {k} two-hour periods from 05:30 UTC. These overlap. Do not add their results or compare them as independent markets. A missing price leaves proceeds unknown.\n\n"
    target=HERE/name
    result=intro+primary+'\n'+extra+'\n[Report checks](Checked-'+str(n)+'.json) · [Independent verification output](Independent-'+str(n)+'.json)\n'
    for path in re.findall(r'\]\((.*?)\)',result):
        if not path.startswith(('Checked-','Independent-')):must((HERE/path).is_file())
    digest=sha256(result.encode()).hexdigest()
    announcement={'report':digest,'history':n,'strong_periods':k,'inputs':SOURCES,'code':sha256(Path(__file__).read_bytes()).hexdigest()}
    a=fixed(name,result)
    b=fixed(f'Checked-{n}.json',json.dumps(announcement,indent=2,sort_keys=True)+'\n')
    print(name,a,b,len(SOURCES))
