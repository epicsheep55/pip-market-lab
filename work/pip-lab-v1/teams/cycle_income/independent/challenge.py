"""Separate ledger walk after both PIP-221 calculator outputs were sealed."""
import collections,csv,datetime,itertools,io,json,sys
from fractions import Fraction
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tape import HERE,CLOCK,SCALE,BEGIN
from tape import panel,blob,check,sig,save,need,COINS
FIRST='dee78bf5d55fc8934c15598c9e9cd7ea79b244add173bd59fc3f7110851eaf49'
SECOND='8edc3b1cc63244ccff9574e63f5f8793f91f56d7bbd0dd219608b9b8338a4da9'
A=json.loads(check(HERE.parent/'Results.json',FIRST))['outputs']
B=json.loads(check(HERE/'Independent.json',SECOND))['record']['digests']
F=40_000_000_000
W=4_000_000_000
N=12*W
DT={d.isoformat():i for i,d in enumerate(CLOCK)}
def read(name):
    base,registry=(HERE,B) if name in B else (HERE.parent,A)
    raw=check(base/name,registry[name])
    return list(csv.DictReader(io.StringIO(raw.decode('ascii'))))
def group(tab):
    obj=collections.defaultdict(list)
    for r in read(tab+'.csv'):
        obj[r['period'],r['bp'],r['case']].append(r)
    return obj
def single(tab):
    g=group(tab)
    need(all(len(a)==1 for a in g.values()))
    return {k:r[0] for k,r in g.items()}
def streak(mask):
    return max([sum(1 for _ in vals) for z,vals in itertools.groupby(mask) if z] or [0])
def endpoint(m):
    y,n=map(int,m.split('-'))
    return 12*y+n
def overlap(starts):
    if not starts:return dict(months=[],shared=0,independent=0)
    clocks=[set(range(endpoint(s),endpoint(s)+12)) for s in starts]
    inter=sorted(set.intersection(*clocks))
    packed=[]
    for c in clocks:
        if not packed or min(c)>max(packed[-1]):packed.append(c)
    return dict(months=[f'{(x-1)//12}-{(x-1)%12+1:02}' for x in inter],shared=len(inter),independent=len(packed))
def count(tab,f):
    return sum(int(t[f]) for t in tab)
def outcome(r,k):return int(r[k])>=N

def annual(a,mo,sales,rolling):
    records={}
    for bp in ('20','50'):
        for case in ('keep','pay','hold','no_sale','no_asset'):
            path=mo['full',bp,case]
            rolling_set=rolling['full',bp,case]
            need(len(path)==83 and len(rolling_set)==72)
            fresh=[]
            y=[]
            for j,r in enumerate(rolling_set):
                sub=path[j:j+12]
                key=(r['month0'],bp,case)
                v=a[key]
                x=mo[key]
                fresh.append(v)
                need([n['month'] for n in x]==[n['month'] for n in sub])
                need(x[-1]['month']==r['month11'])
                for fld in ('net','sales','paid'):
                    need(count(x,fld)==int(v[fld]))
                start_cap=F if not j else int(path[j-1]['settled'])
                start_mark=F if not j else int(path[j-1]['marked'])
                delta=int(sub[-1]['settled'])-start_cap+count(sub,'paid')
                mtm=int(sub[-1]['marked'])-start_mark+count(sub,'paid')
                need(delta==int(r['realized_net']) and mtm==int(r['change_marked_incl_paid']))
                need((start_cap,start_mark)==(int(r['starting_settled']),int(r['starting_marked'])))
                need(count(sub,'sales')==int(r['sales']) and count(sub,'paid')==int(r['paid']))
                need(sum(int(o['paid'])==W for o in sub)==int(r['paid_months']))
                need(sum(int(o['net'])>=W for o in sub)==int(r['hit_months']))
                need(count(x,'paid')+int(v['end_cash'])==F+int(v['net']))
                y.append((r['month0'],v['net'],delta,mtm))
            archive={}
            for year in ('2020','2021','2022','2023','2024','2025'):
                subset=[r for r in fresh if r['period'][:4]==year]
                ix=range((int(year)-2020)*12,(int(year)-2019)*12)
                z=[rolling_set[i] for i in ix]
                need(len(subset)==12 and subset[0]['period']==year+'-01')
                archive[year]=dict(fresh=sum(outcome(r,'net') for r in subset),rolling=sum(outcome(r,'realized_net') for r in z),mark=sum(outcome(r,'change_marked_incl_paid') for r in z),fresh_january=int(subset[0]['net']),net_january=int(z[0]['realized_net']),paid_january=int(z[0]['paid']),marked_january=int(z[0]['change_marked_incl_paid']))
            got=[r['period'] for r in fresh if outcome(r,'net')]
            live=[r['period'] for r in fresh if outcome(r,'net') and int(r['excess'])==0]
            clean=[r['period'] for r in fresh if outcome(r,'net') and int(r['excess'])==0 and int(r['denied'])==0]
            real=[r['month0'] for r in rolling_set if outcome(r,'realized_net')]
            marked=[r['month0'] for r in rolling_set if outcome(r,'change_marked_incl_paid')]
            better=sum(int(r['net'])>int(a[r['period'],bp,'hold']['net'])for r in fresh)
            def extreme(rows,name,select):
                z=select(rows,key=lambda x:int(x[name]))
                return [z.get('period') if 'month0' not in z else z['month0'],int(z[name])]
            records[bp+'/'+case]=dict(years=archive,fresh=got,conditional_if_excess_removed=live,clean=clean,realized_rolling=real,marked_rolling=marked,
                shared_fresh=overlap(got),shared_realized=overlap(real),shared_marked=overlap(marked),
                positive=sum(int(v['net'])>0 for v in fresh),ahead_of_hold=better,largest_sales=max(int(v['sales']) for v in fresh),
                most_full_paid_fresh=max(int(v['full_paid']) for v in fresh),most_full_paid_rolling=max(int(v['paid_months']) for v in rolling_set),
                most_paid_fresh=max(int(v['paid']) for v in fresh),most_paid_rolling=max(int(v['paid']) for v in rolling_set),
                best=extreme(fresh,'net',max),worst=extreme(fresh,'net',min),
                best_rolling=extreme(rolling_set,'realized_net',max),best_rolling_marked=extreme(rolling_set,'change_marked_incl_paid',max),
                worst_rolling=extreme(rolling_set,'realized_net',min),worst_rolling_marked=extreme(rolling_set,'change_marked_incl_paid',min),
                rolling_table_match=len(y),goal_before_plan=12*W)
    return records

def walk():
    a=single('Accounts')
    m=group('Months')
    s=group('Sales')
    l=group('Limits')
    d=group('Daily')
    v=group('Votes')
    e=single('Details')
    u=single('Declines')
    rr=group('Rolling')
    p=panel()
    counts=collections.Counter()
    limit_test=collections.Counter()
    n_initial=0
    for key,account in a.items():
        scope,bp,case=key
        mm=m[key]
        amount=10000-int(bp)
        first=DT[mm[0]['month']+'-01']
        last=next((i for i in range(first,len(CLOCK)) if CLOCK[i].isoformat()[:7]>mm[-1]['month']),len(CLOCK))
        ends={ix['month']:ix for ix in mm}
        start=collections.defaultdict(list)
        finish=collections.defaultdict(list)
        for t in s[key]:
            need(t['buy']<=t['sell'])
            start[t['buy']].append(t)
            finish[t['sell']].append(t)
        reject=collections.defaultdict(list)
        for t in l[key]:
            prior=p[t['name']][DT[t['date']]-2]
            need(prior.volume==int(t['lagged_qty_e8']))
            units=Fraction(int(t['debit'])*amount*SCALE,10**10*int(t['open_e8']))
            need(100*int(t['occurrences'])*units*SCALE > prior.volume)
            if t['side']=='buy':reject[t['date']].append(t)
            else:
                got=[z for z in finish[t['date']] if z['symbol']==t['name']]
                need(len(got)==1 and int(got[0]['excess'])==1)
                need(p[t['name']][DT[got[0]['buy']]].open==int(t['open_e8']))
            limit_test[t['side']]+=1
        need(sum(len(x) for x in reject.values())==int(account['denied']))
        need(count(s[key],'excess')==int(account['excess']))
        peak=water=F
        free=F
        inventory={}
        paid=0
        worst=retired=0
        max_lots=0
        total=0
        rows={r['date']:r for r in d[key]}
        votes={r['date']:r for r in v[key]}
        exclusion=a[scope,bp,'keep']['best_symbol'] if case=='no_asset' else ''
        need(exclusion==e[key]['chosen_exclusion'])
        if case=='no_sale':
            top=s[scope,bp,'keep'][int(a[scope,bp,'keep']['best_seq'])-1]
            need(e[key]['chosen_skip']==top['buy']+' '+top['symbol'])
            need(all(o['symbol']!=top['symbol'] for o in start[top['buy']]))
        for i in range(first,last):
            here=CLOCK[i].isoformat()
            pre={name for name in inventory}
            exits=finish.get(here,[])
            out=[t for t in exits if t['reason'] in ('gap','rank')]
            late=[t for t in exits if t['reason'] not in ('gap','rank')]
            for t in out:
                need(inventory.pop(t['symbol'])==t)
                free+=int(t['credit'])
            settled=free+sum(int(o['debit']) for o in inventory.values())
            for t in start.get(here,[])+reject.get(here,[]):
                k=t.get('symbol',t.get('name'))
                need(t.get('side','buy')=='buy')
                need(k not in pre and k not in inventory)
                need(CLOCK[i].weekday()==0 and last-i>=7)
                need(int(t['debit'])==settled*775//10**8*10000)
                if t.get('side')=='buy':
                    need(p[k][i].open==int(t['open_e8']))
                    continue
                inventory[k]=t
                free-=int(t['debit'])
                need(free>=0)
                counts['entries']+=1
            active=len(inventory)
            max_lots=max(max_lots,active)
            need(active<=3)
            if case!='hold' and CLOCK[i].weekday()==0 and last-i>=7:
                q=votes[here]
                scores={k:Fraction(h[i-2].close,h[i-30].close) for k,h in p.items() if k!=exclusion}
                up=sorted([k for k in scores if scores[k]>1],key=lambda k:(-scores[k],k))
                need(q['known']==CLOCK[i-2].isoformat() and int(q['rising'])==len(up))
                need(q['entry_list'].split()==up[:3] and q['held'].split()==sorted(inventory))
                counts['votes']+=1
            for t in late:
                need(inventory.pop(t['symbol'])==t)
                free+=int(t['credit'])
            total+=sum(int(t['net']) for t in exits)
            settled=free+sum(int(o['debit']) for o in inventory.values())
            need(settled+paid==F+total)
            close=i+1==last or CLOCK[i+1].month!=CLOCK[i].month
            withdraw=max(0,min(free,settled-F,W))//10000*10000 if close and case=='pay' else 0
            paid+=withdraw
            free-=withdraw
            settled-=withdraw
            need(free>=0 and (not withdraw or settled>=F))
            if key in d and rows or close:
                mark=free+sum((int(o['debit'])*p[k][i].close*amount**2)//(10**8*p[k][DT[o['buy']]].open) for k,o in inventory.items())
                peak=max(peak,mark+paid)
                water=max(water,settled+paid)
                worst=max(worst,peak-mark-paid)
                retired=max(retired,water-settled-paid)
                if rows:
                    r=rows[here]
                    expected=[active,len(inventory),free,settled,mark,withdraw,paid,peak,peak-mark-paid,water,water-settled-paid]
                    need([int(r[col]) for col in 'active lots cash settled marked paid paid_total peak draw settled_peak settled_draw'.split()]==expected, 'daily '+repr((key,here)))
                    counts['daily']+=1
                if close:
                    r=ends[here[:7]]
                    need([int(r[f]) for f in ('free','settled','marked','paid','lots')]==[free,settled,mark,withdraw,len(inventory)])
                    counts['month_ends']+=1
            counts['account_days']+=1
        need(paid==int(account['paid']) and free==int(account['end_cash']) and free+paid==F+int(account['net']))
        need(not inventory)
        if rows:
            need(worst==int(account['worst']) and retired==int(account['settled_worst']))
            need(water==int(e[key]['peak_settled']))
        z=e[key]
        need(max_lots==int(z['peak_slots']))
        need(len(votes)==int(z['reviews']))
        need(int(z['most_paid_streak'])==streak(int(r['paid'])==W for r in mm))
        need(int(z['most_hit_streak'])==streak(int(r['net'])>=W for r in mm))
        need(int(z['target'])==W*len(mm))
        need(int(z['shortfall'])==W*len(mm)-int(account['net']))
        need(int(z['mean_net_micro'])==int(account['net'])//len(mm))
        need(int(z['end_before_best'])==F+int(account['net'])-max(0,int(account['best_net'])))
        need(int(z['end_before_asset'])==F+int(account['net'])-max(0,int(account['best_total'])))
        q=u[key]
        n_initial+=q['marked_peak']=='initial'
        need(q['marked_peak'].replace('initial','start')==z['peak_from'] and q['marked_trough']==z['trough'])
        for name in ('marked','settled'):
            need(int(z[name+'_ppm'])==Fraction(q[name+'_ratio'])*1_000_000//1)
        counts['account_checks']+=1
    expected={'daily':'Daily','entries':'Sales','votes':'Votes','month_ends':'Months','account_checks':'Accounts'}
    for name,table in expected.items():need(counts[name]==len(read(table+'.csv')))
    return dict(counts=counts,volume=limit_test,initial_peak_label=n_initial,annual=annual(a,m,s,rr))

if __name__=='__main__':
    out=walk()
    save('Challenge.json',dict(script=sig(blob(HERE/'challenge.py')),lead=FIRST,independent=SECOND,**out))
    print(out['counts'],out['volume'],out['initial_peak_label'])
