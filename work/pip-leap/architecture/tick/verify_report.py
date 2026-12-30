"""Offline verification from normalized public rows in the extracted tick kit."""
from pathlib import Path
import csv,hashlib,io,json,math
from collections import Counter,defaultdict
from statistics import mean
ROOT=Path(__file__).resolve().parent
def check(x):
    if not x:raise ValueError('Check failed')
def bytes_of(fn):
    f=ROOT/fn
    check(f.resolve()==f and f.parent==ROOT)
    return f.read_bytes()
def verify_files():
    paths=set()
    for line in bytes_of('SHA256SUMS.txt').decode('utf8').splitlines():
        wanted,k=line.split('  ',1)
        check(k not in paths and k==Path(k).name)
        paths.add(k)
        check(hashlib.sha256(bytes_of(k)).hexdigest()==wanted)
    check({'Summary.json','Ballots.json','Clocks.json','Flags.csv','Timing.csv','verify_report.py',
           'timing_math.py','attribution.py'}<=paths)
    print(len(paths),'files match the kit inventory.')
def load(fn):return json.loads(bytes_of(fn))
def pass_mask(mask):
    check(len(mask)==12 and set(mask)<=set('01'))
    return mask.startswith('11') and mask.count('1')>=10
def state(r,k):
    if not r['eligible']:return 'unsupported'
    choices={(pass_mask(a)!=r['passed'],pass_mask(b)!=r['passed'])for a,b in r['case'][k]['paths']}
    check(len(choices)>0)
    if len(choices)!=1:return 'ambiguous'
    return {(False,False):'neither',(True,False):'down',(False,True):'up',(True,True):'both'}[choices.pop()]
def eq(x,y):
    check(x==y or (None not in [x,y] and math.isclose(x,y,abs_tol=1e-11,rel_tol=1e-11)))
def check_set(rows,rubric,k):
    counts=Counter(state(r,k) for r in rows)
    check(rubric['total']==len(rows))
    for label,v in rubric['states'].items():check(counts[label]==v)
    n=sum(counts[x]for x in ['both','down','up']);w=n+counts['neither']
    check((n,w)==(rubric['changed'],rubric['resolved']))
    eq(rubric['fraction'],n/w if w else None)
    eq(rubric['lower'],n/len(rows) if rows else None)
    eq(rubric['upper'],(len(rows)-w+n)/len(rows) if rows else None)
def check_price(rows,p):
    marks=[r for r in rows if r['later'] is not None]
    check(len(marks)==p['paired'] and len(rows)==p['count'])
    for k,c in [('net',.998),('gross',1)]:
        values=defaultdict(list)
        for r in marks:
            v=r['later']
            check(900<=v['at']-r['decision']<=1080)
            check(v['at']<=v['received']<=r['decision']+1120)
            m=100*(c*v['bid']/r['ask']-1)
            eq(v[k],m);values[r['slot']].append(m)
        eq(p[k],mean(mean(g) for g in values.values()) if values else None)
        check(sum(v>0 for g in values.values()for v in g)==p[k+'_positive'])
def verify():
    verify_files()
    import timing_math as m,attribution
    s=load('Summary.json');t=load('Clocks.json');z=load('Ballots.json');d=s['summary']
    check(len(z['rows'])==d['rows'] and z['n']==d['n']==t['n'])
    votes=[r for r in z['rows'] if 'mask' in r]
    check(len(votes)==d['complete'])
    flags=[];nines=[];rest=[]
    for r in votes:
        check(r['yes']==r['mask'].count('1') and r['passed']==pass_mask(r['mask']))
        if r['passed']:flags.append(r)
        elif r['yes']==9 and r['mask'].startswith('11'):nines.append(r)
        else:rest.append(r)
    sets=dict(flags=flags,nines=nines,other=rest)
    for i in (10,11,12):sets['yes'+str(i)]=[r for r in flags if r['yes']==i]
    for i in (0,1,2):sets['in_book'+str(i)]=[r for r in flags if r.get('case',{}).get('in_book')==i]
    for cohort,rs in sets.items():
        slots=defaultdict(list)
        for r in rs:slots[r['slot']].append(r)
        for model,c in d['cohorts'][cohort].items():
            check_set(rs,c,model)
            for j,u in c['by_slot'].items():check_set(slots[int(j)],u,model)
    for name in ('flags','nines'):
        rs=sets[name];stats=d['price'][name]
        check_price(rs,stats['overall'])
        for label in ('sensitive','stable','ambiguous','unsupported'):
            ids={'sensitive':('down','up','both'),'stable':('neither',)}.get(label,(label,))
            check_price([r for r in rs if state(r,'linked') in ids],stats[label])
    rows=[];index={(r['slot'],r['symbol']):r for r in flags}
    check(len(index)==len(flags))
    for j in range(t['n']):
        pool=t['candidates'][str(j)]
        check((pool is None)==(z['slots'][str(j)]['status']=='missing'))
        check(sorted(r['symbol']for r in flags if r['slot']==j)==sorted(r['symbol']for r in pool or []))
        if not pool:continue
        for r in pool:
            original=index[j,r['symbol']]
            check(all(original[k]==v for k,v in r.items()if k!='volume'))
        check(m.choose(pool)==pool)
        rows.append(m.measure(pool[0],t['marks'][str(j)]))
    check(rows==t['rows'])
    check(m.report(rows)==t['results']==s['timing'])
    check(attribution.describe(t)==s['attribution'])
    csvrows=lambda f:list(csv.DictReader(io.StringIO(bytes_of(f).decode('utf-8-sig'))))
    listed=csvrows('Flags.csv')
    check(len(listed)==len(flags)+len(nines))
    source={(r['slot']+1,r['base'],r['quote']):r for r in flags+nines}
    for item in listed:
        r=source.pop((int(item['start']),item['base'],item['quote']))
        check(int(item['yes'])==r['yes'] and item['status']==state(r,'linked'))
        check(float(item['ask'])==r['ask'])
        from fractions import Fraction as F
        a=F(item['ask'])
        step=(r.get('case') or {}).get('step')
        if step and (a/F(step)).denominator==1:
            flat=F(item['flat_or_better']);positive=F(item['positive']);grid_tick=F(step)
            check(flat%grid_tick==0 and positive%grid_tick==0)
            check(499*(flat-grid_tick)<500*a<=499*flat)
            check(499*(positive-grid_tick)<=500*a<499*positive)
            if r.get('later'):
                gap=(F(str(r['later']['bid']))-flat)/grid_tick
                check((gap.denominator!=1 and not item['margin_ticks']) or str(gap)==item['margin_ticks'])
        else:check(not item['flat_or_better'] and not item['positive'] and not item['margin_ticks'])
        if r.get('later'):
            v=F(str(r['later']['bid']))
            change=82*(499*v-500*a)/(500*a)
            check(float(change)==float(item['example_cents']))
            check(item['net_sign']==('negative' if change<0 else 'flat' if change==0 else 'positive'))
        else:check(not item['example_cents'] and not item['net_sign'])
        eq(float(item['net_pct']) if item['net_pct'] else None,(r.get('later')or {}).get('net'))
    check(not source)
    lines=csvrows('Timing.csv')
    check(len(lines)==t['n'])
    check([r['pair'] for r in lines if r['pair']]==[r['symbol']for r in rows])
    for r in rows:
        pair=lines[r['slot']]
        check(pair['pair']==r['symbol'])
        eq(float(pair['difference_pp']) if pair['difference_pp'] else None,r['difference'])
    print('Matched',len(votes),'complete ballots,',len(flags),'original flags and',len(rows),'timing selections.')
    print('Public research observations. No wallet or order verification.')
if __name__=='__main__':verify()
