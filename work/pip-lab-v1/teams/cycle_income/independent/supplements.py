"""Verify two sealed supplementary studies. Price data stay local."""
import csv,collections,io,itertools,json,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tape import sig,save,blob,need,check,HERE
DRAWA='d272d25dbd3bc53712244c44971b21730b3cb66673214688a8f9a34a19d42886'
DRAWB='5a3d6a20d532cbf1bcfcdc947f40921d85edaf5942d2d6b638cd199ee6124cac'
COUNTA='fe4789c1c7a23f0d9fd02fab3aa0d072afaf1e2b4aa8f2426380051ba0bb0ec4'
COUNTB='d7034a5f8d35d07b5f8699d829a62493b02a8fb4c4af06e2f61e327c2862ceaa'
FUND=40_000_000_000
GOAL=4_000_000_000

def book(path,pin):
    return list(csv.DictReader(io.StringIO(check(path,pin).decode('ascii'),newline='')))

def bykey(rows,*cols):
    result={tuple(r[k] for k in cols):r for r in rows}
    need(len(result)==len(rows))
    return result

def days():
    given=json.loads(check(HERE.parent/'CountResults.json',COUNTA))
    rebuilt=json.loads(check(HERE/'count'/'Receipt.json',COUNTB))['record']['outputs']
    def get(name,field):
        return book(HERE.parent/name,given[field]),book(HERE/'count'/name,rebuilt[name]['digest'])
    a,b=get('Count.csv','summary')
    need(a==b)
    x,y=get('Intervals.csv','intervals')
    p,q=(bykey(tab,'period','symbol','buy') for tab in (x,y))
    need(p.keys()==q.keys())
    chosen=book(HERE/'count'/'FeasiblePerName.csv',rebuilt['FeasiblePerName.csv']['digest'])
    grp=collections.defaultdict(list)
    for r in chosen:
        lot=q[r['period'],r['symbol'],r['buy']]
        need(all(r[k]==lot[k] for k in r))
        grp[r['period'],r['symbol']].append(r)
    collected=collections.Counter()
    for (period,symbol),rr in grp.items():
        need(all(a['sell']<b['buy'] for a,b in zip(rr,rr[1:])))
        collected[period]+=len(rr)
    ties=changes=0
    blocks=collections.defaultdict(set)
    other=collections.defaultdict(set)
    for code,main in p.items():
        alt=q[code]
        need(all(main[x]==alt[x] for x in main if x!='witness'))
        for row,groups in ((main,blocks),(alt,other)):
            need(row['buy']<=row['witness']<=row['sell'])
            groups[code[:2]].add(row['witness'])
    need(other==blocks)
    groups=collections.Counter()
    for key,w in blocks.items():
        need(len(grp[key])==len(w))
        groups[key[0]]+=len(w)
    for k,r in p.items():
        valid=sorted(t for t in blocks[k[:2]] if r['buy']<=t<=r['sell'])
        need(q[k]['witness']==valid[0])
        ties+=len(valid)>1
        changes+=q[k]['witness']!=r['witness']
    for section,table in itertools.groupby(sorted(x,key=lambda r:(r['period'],r['symbol'],r['sell'],r['buy'])),key=lambda r:(r['period'],r['symbol'])):
        at=''
        for r in table:
            if at<r['buy']:at=r['sell']
            need(r['witness']==at)
    n=collections.Counter(r['period'] for r in x)
    for r in a:
        k=r['period']
        need(int(r['candidates'])==n[k] and int(r['upper'])==collected[k]==groups[k])
        need(int(r['upper'])>=max(int(r['actual20']),int(r['actual50'])))
    yes=[r for r in a if len(r['period'])==7]
    return dict(sources=[COUNTA,COUNTB],match_periods=len(a),match_intervals=len(p),duplicated_loci=ties,
                different_valid_days=changes,groups=sum(groups.values()),symbol_periods=len(blocks),proof_size=len(chosen),
                highest=max(yes,key=lambda r:int(r['upper'])),lowest=min(yes,key=lambda r:int(r['upper'])),
                upper100=sum(int(r['upper'])>=100 for r in yes),major=[r for r in a if r not in yes])

def take():
    a=json.loads(check(HERE.parent/'DrawResults.json',DRAWA))['files']
    b=json.loads(check(HERE/'draw'/'Receipt.json',DRAWB))['result']['outputs']
    def rows(name):
        f=name+'.csv'
        if f in a:
            need(a[f]==b[f])
            check(HERE.parent/f,a[f])
        return book(HERE/'draw'/f,b[f])
    ac=rows('DrawAccounts')
    ms=rows('DrawMonths')
    sl=rows('DrawSales')
    reports=rows('Payments')
    comps=rows('Vs')
    names=rows('Names')
    totals=bykey(ac,'period','bp')
    result=bykey(comps,'period','bp')
    raw=book(HERE.parent/'DrawDetails.csv',a['DrawDetails.csv'])
    extra=bykey(raw,'period','bp')
    by_month=collections.defaultdict(list)
    by_sales=collections.defaultdict(list)
    by_name=collections.defaultdict(list)
    late_income=0
    for r in ms:by_month[r['period'],r['bp']].append(r)
    for r in sl:by_sales[r['period'],r['bp'],r['month']].append(r)
    for r in names:by_name[r['period'],r['bp']].append(r)
    need(set(totals)==set(extra)==set(result)==set(by_month)==set(by_name))
    for k,t in totals.items():
        v,h=result[k],extra[k]
        need(int(v['short_cash'])==int(h['shortfall']))
        need(int(v['change_from_hold'])==sum(int(r['change']) for r in by_name[k]))
        need(int(v['net'])==sum(int(r['draw_net']) for r in by_name[k]))
        need(int(v['hold_gain'])==sum(int(r['hold_net']) for r in by_name[k]))
        need(int(t['end_cash'])-FUND==int(h['remaining_vs_principal']))
        need(int(t['net'])==int(t['paid'])+int(t['end_cash'])-FUND)
        need(int(t['buys'])+int(t['denied'])==3)
        prior=FUND
        cash=FUND-int(t['buys'])*3_100_000_000
        reserve={n:3_100_000_000 for n in ('BTC','ETH','BNB')}
        for j,r in enumerate(by_month[k]):
            fractions=int(r['fraction'])
            gap=GOAL+FUND-prior
            g=int(r['forecast'])
            need(int(r['need'])==gap)
            if j==len(by_month[k])-1:
                need(fractions==10000)
            elif g<gap or gap<=0:
                need(fractions==0)
            else:
                need((fractions-1)*g<gap*10000<=fractions*g)
            legs=by_sales.get((*k,r['month']),[])
            slices={n:b*fractions//10000 for n,b in reserve.items() if b*fractions>=10000}
            need(slices=={leg['symbol']:int(leg['basis'])for leg in legs})
            need(sum(slices.values())==int(r['removed']) and len(legs)==int(r['legs']))
            need(sum(int(z['credit']) for z in legs)==int(r['credit']))
            for n,basis in slices.items():
                reserve[n]-=basis
            cash+=int(r['credit'])
            before=cash+sum(reserve.values())
            pp=int(r['paid'])
            need(before-pp==int(r['settled']))
            headroom=min(cash,GOAL,before-FUND,int(r['marked'])+pp-FUND)
            need(pp==max(0,headroom)//10000*10000)
            need(int(r['net'])==before-prior)
            cash-=pp
            need(cash==int(r['free']))
            prior=before-pp
            late_income+=pp>0 and not legs
        need(not sum(reserve.values()))
        need(cash==int(t['end_cash']))
    for r in reports:
        key=(r['period'],r['bp'])
        z=[m for m in by_month[key] if r['first']<=m['month']<=r['last']]
        need(len(z)==12)
        need(sum(int(x['net']) for x in z)==int(r['delta_net']))
        need(sum(int(x['paid']) for x in z)==int(r['delta_paid']))
        need(sum(int(x['paid'])==GOAL for x in z)==int(r['met']))
        need(sum(int(x['paid'])>0 for x in z)==int(r['positive']))
        need(int(r['delta_paid'])+int(r['ending_settled'])-int(r['opening_settled'])==int(r['delta_net']))
    answers={}
    for rate in ('20','50'):
        ans={}
        for name in ('rolling','fresh'):
            group=[v for v in reports if (v['period']=='full')==(name=='rolling') and v['bp']==rate]
            need(len(group)==72)
            ans[name]=dict(windows=len(group),met_all=sum(int(o['met'])==12 for o in group),
                highest=max(group,key=lambda z:int(z['delta_paid'])),most_met=max(int(z['met'])for z in group),
                longest=max(int(z['streak'])for z in group),positive=sum(int(o['delta_paid'])>0 for o in group),
                meets_net=sum(int(o['delta_net'])>=12*GOAL for o in group))
        y=[v for v in comps if v['bp']==rate and len(v['period'])==7]
        former=[q for q in y if int(q['hold_gain'])>=12*GOAL]
        most=max(former,key=lambda q:int(q['hold_gain']))
        ans['earlier_hold_hits']=dict(count=len(former),best_hold=most,best_hold_by_name=by_name[most['period'],rate],
              largest_paid=max(int(q['paid'])for q in former),most_met=max(12-int(q['missed_full'])for q in former))
        ans['beats_hold']=sum(int(o['change_from_hold'])>0 for o in y)
        ans['pays_more_than_keep']=sum(int(o['change_from_keep_paid'])>0 for o in y)
        ans['full']=totals['full',rate]
        answers[rate]=ans
    return dict(sources=[DRAWA,DRAWB],accounts=len(ac),months=len(ms),sales=len(sl),shares=len(names),windows=len(reports),
        identical_fields=sum(len(v)*len(v[0]) for v in (ac,ms,sl)),positive_without_sale=late_income,
        denials=sum(int(t['denied']) for t in ac),excess=sum(int(t['excess']) for t in ac),rates=answers)

if __name__=='__main__':
    out=dict(check=sig(blob(HERE/'supplements.py')),draw=take(),count=days())
    save('SupplementCheck.json',out)
    print(out['count'])
    print({k:v for k,v in out['draw'].items() if k not in ('rates','sources')})
