"""Independent arithmetic check of transcribed public aggregate sources and 2020 QQQ control."""
from pathlib import Path
from decimal import Decimal as D
from collections import defaultdict
import csv,json,sys,itertools,math
H=Path(__file__).resolve().parent
B=H.parent
sys.path.insert(0,str(H))
import replay as c
from specialists import sheet,report,close,errors

def main():
    c.use(H/'public_check.py');c.use(H/'specialists.py')
    c.use(B/'Public.json','3675399f62480fae58a0e83ea4b333888065c26cae11ac6a7a1ba97df898a1bb')
    pub=report('Public.json')
    for f,h in pub['inputs'].items():c.use(c.L/f,h)
    for f,h in pub['outputs'].items():c.use(B/f,h)
    stock,prices=c.read()
    dates=list(prices)
    qqq={r['Date']:D(r['QQQ']) for r in sheet('../../multi_asset/Adjusted.csv')}
    for d,v in prices.items():v['QQQ']=qqq[d]
    ends={int(d[:4]):d for d in dates}
    slots=sheet('independent/Slots.csv')
    byyear={}
    for r in slots:
        for year,field in ((int(r['year'])-1,'prior'),(int(r['year']),'forward')):
            byyear[r['ticker'],year]=D(r[field])*100
    refs={}
    for filename in ('earlier/Sixth.csv','earlier/comparisons.csv','Published.csv','BoundaryPublic.csv'):
        for r in sheet(filename):
            v=D(r['return_pct']);refs[r['ticker'],int(r['year'])]=(v,v-D('.005'),v+D('.005'))
    for r in sheet('IssuerGraphs.csv'):
        a,b,h=map(D,(r['start'],r['end'],r['half_unit']))
        refs[r['ticker'],int(r['year'])]=tuple((y/x-1)*100 for x,y in [(a,b),(a+h,b-h),(a-h,b+h)])
    checks={}
    for r in report('chips/Comparison_v2.json')['tests']:
        if r['window'] in ('signal','half','fresh','carry'):
            checks[r['ticker'],r['start']]=(r['end'],r['price_factor'],r['reconstructed_factor'])
    for r in sheet('nonchips/Comparisons.csv'):
        checks[r['ticker'],r['start']]=(r['end'],D(r['price_factor']),D(r['prior_close_factor']))
    endpoint_errors=[]
    for r in sheet('EndpointChecks.csv'):
        s,d=r['ticker'],r['start']
        e,p,q=checks[s,d]; c.must(r['end']==e,'endpoint')
        local=prices[e][s]/prices[d][s];diff=(local-q)*100
        for x,k in [(local,'archive_pct'),(p,'market_price_pct'),(q,'reconstructed_pct')]:
            close((x-1)*100,r[k],'pp')
        close(diff,r['difference_pp'],'pp')
        c.must(r['status']=='close' and abs(diff)<=D('0.1'),'20 checks')
        endpoint_errors.append(abs(diff))
        if d=='2025-12-31':refs[s,2026]=((q-1)*100,None,None)
    c.must(len(checks)==len(endpoint_errors)==20,'endpoint count')
    def band(delta):
        if abs(delta)<=D('0.10'):return 'close'
        return 'inspect' if abs(delta)<=D('0.50') else 'material'
    count=within=0;unresolved=[];funds={}
    combined=sheet('PublicChecks.csv')+sheet('FundChecks.csv')
    for r in combined:
        s,year=r['ticker'],int(r['year']);d,e=ends[year-1],ends[year]
        actual=(prices[e][s]/prices[d][s]-1)*100
        v,lo,hi=refs[s,year]
        c.must(d==r['start'] and e==r['end'],'clock')
        close(actual,r['archive_pct'],'pp');close(v,r['external_pct'],'pp');close(actual-v,r['difference_pp'],'pp')
        c.must(band(actual-v)==r['threshold'],'annual class')
        if lo is not None:
            close(lo,r['source_lower'],'pp');close(hi,r['source_upper'],'pp')
            c.must(str(lo<=actual<=hi)==r['inside_display_precision'],'interval')
        if s=='QQQ':
            funds[year]=actual-v
            continue
        close(byyear[s,year],actual,'pp')
        count+=r['threshold']=='close'
        within+=lo is not None and lo<=actual<=hi
        if r['threshold']!='close':unresolved.append((s,year))
    c.must(len(combined)==110 and set(unresolved)=={('DHR',2016)},'count')
    matching=0
    for r in sheet('Adjudication.csv'):
        s,y=r['ticker'],int(r['selection'])
        slot=next(o for o in slots if o['year']==str(y) and o['ticker']==s)
        c.must(slot['rank']==r['rank'],'rank')
        ok=True
        for role,t in [('prior',y-1),('forward',y)]:
            local=byyear[s,t];public=refs[s,t][0]
            close(local,r[role+'_local'],'pp');close(public,r[role+'_public'],'pp')
            close(local-public,r[role+'_diff_pp'],'pp')
            c.must(r[role+'_status']==band(local-public),'role status')
            ok &= band(local-public)=='close'
        c.must(str(ok)==r['both_close'],'status');matching+=ok
    positive=0
    for r in sheet('Edges.csv'):
        y=int(r['selection'])-1
        x=next(v for v in slots if int(v['year'])==y+1 and v['rank']=='5')
        c.must(r['fifth']==x['ticker'] and r['sixth']==x['sixth'],'boundary')
        m,l,h=refs[x['ticker'],y];n,a,b=refs[x['sixth'],y]
        close(n,r['sixth_reference_pct'],'pp');close(D(x['sixth_return'])*100-n,r['sixth_diff_pp'],'pp')
        for result,k in [(m-n,'fifth_minus_sixth_reference_pp'),(l-b,'conservative_gap_pp'),(h-a,'favorable_gap_pp')]:close(result,r[k],'pp')
        positive+=l>b

    # Conditional reconstruction. Reference the local paths only for distribution weights.
    flows=sheet('Dividends.csv')
    def adjust(s,d,e,start,finish,variant):
        amount=start
        for t in (p for p in flows if p['ticker']==s and d<p['ex_date']<=e):
            dt=t['ex_date'] if variant=='ex_close' else dates[dates.index(t['ex_date'])-1]
            amount-=D(t['cash_usd_per_year_end_share'])*prices[d][s]/prices[dt][s]
        return finish/amount
    marked={(r['ticker'],int(r['year_end'][:4])):(D(r['value_usd']),D(r['shares'])) for r in sheet('FundMarks.csv')}
    early={(r['ticker'],int(r['year'])):r for r in sheet('earlier/PriceCheck.csv')}
    outliers=sheet('Outliers.csv')
    expected={key for key,v in byyear.items() if key[1]<=2025 and (v>100 or v<-40)}
    c.must(len(expected)==len(outliers)==22 and expected=={(r['ticker'],int(r['year'])) for r in outliers},'outliers')
    inside=outside=unknown=0
    for r in outliers:
        s,y=r['ticker'],int(r['year'])
        if (s,y) in early:
            e=early[s,y];px=D(e['price_pct']);adj=D(e['prior_pct']);flag=e['prior_inside']
        elif y==2025:
            e,p,t=checks[s,'2024-12-31'];px=(p-1)*100;adj=(t-1)*100;flag=''
        else:
            split={('TSLA',2020):5,('NVDA',2021):4,('NVDA',2024):10,('AVGO',2024):10}.get((s,y),1)
            a,q=marked[s,y-1];b,u=marked[s,y]
            px=((b/u)/(a/q/split)-1)*100
            est=[(adjust(s,ends[y-1],ends[y],(a-shift)/q/split,(b+shift)/u,'prior_close')-1)*100
                 for shift in [D('-0.5'),D(0),D('0.5')]]
            adj=est[1];flag=str(est[0]<=byyear[s,y]<=est[2])
        close(px,r['public_price_pct'],'pp');close(adj,r['adjusted_pct'],'pp')
        close(byyear[s,y],r['original_pct'],'pp');close(byyear[s,y]-adj,r['difference_pp'],'pp')
        c.must(flag==r['inside_mark_bounds'],'outlier bounds')
        inside+=flag=='True';outside+=flag=='False';unknown+=not flag
    periods=sheet('SinglePeriods.csv');first={}
    for r in sheet('FirstLeg.csv'):
        s=r['ticker'];d=r['start'];e=r['end']
        p=next(t for t in periods if t['ticker']==s)
        c.must((d,e)==(p['start'],p['end']),'single dates')
        opening=D(p['starting_dollar_per_final_share_if_dividend'] or '1')
        prices_only=D(p['price_factor']);local=prices[e][s]/prices[d][s]
        ex=adjust(s,d,e,opening,opening*prices_only,'ex_close')
        back=adjust(s,d,e,opening,opening*prices_only,'prior_close')
        for k,v in [('price',prices_only),('ex_close',ex),('prior_close',back)]:
            close((v-1)*100,r[k+'_pct'],'pp');close((local-v)*100,r[k+'_diff_pp'],'pp')
        cash=[t for t in flows if t['ticker']==s and d<t['ex_date']<=e]
        paid=sum(D(t['cash_usd_per_year_end_share']) for t in cash if t['paid_on']<=e)/opening
        due=sum(D(t['cash_usd_per_year_end_share']) for t in cash if t['paid_on']>e)/opening
        close(paid,r['cash_paid_factor']);close(due,r['cash_due_factor'])
        if s!='QQQ':
            c.must(all(t['paid_on']<='2026-01-06' for t in cash),'paid too late')
            first[s]=(prices_only,back,paid,due)
    c.must(len(first)==5,'prior five')
    specialists=report('independent/Specialists.json')['replaced_final_five']
    totalchecks=0
    for r in sheet('Repriced.csv'):
        lab=r['cost'];start=r['start'];fee=c.CHARGES[lab]
        ours=specialists[start+'_'+lab]
        for k,field in [('price','incoming_price'),('previous','incoming_adjusted'),('cash','incoming_paid'),('original','baseline')]:
            close(ours[k],r[field],'usd');totalchecks+=1
        delayed=sum((D(7999)/(1+fee))*t*(1-fee)-1 for (s,d),(e,p,t) in checks.items() if d=='2026-01-07')
        close(delayed,r['fresh_delayed_40000'],'usd');totalchecks+=1
        if start=='2025-03':
            for k,field in [('price','both_price'),('previous','both_adjusted'),('cash','both_paid'),('cash','both_paid_by_jan6')]:
                capital=D(0)
                for s,(price,adjusted,paid,due) in first.items():
                    f=adjusted if k=='previous' else price
                    dist=(paid+(due if field.endswith('jan6') else 0)) if k=='cash' else 0
                    capital+=D(7999)/(1+fee)*(f*(1-fee)+dist)-1
                # Incoming total is affine in the fixed cost deducted from the common budget.
                expected=(D(ours[k])+5)*(capital-5)/(D(r['funds'])-5)-5
                close(expected,r[field],'usd');totalchecks+=1
    summary=dict(annual_and_half_years=len(byyear),close=count,material=len(unresolved),inside_annual_display=within,
        slots_both_close=matching,complete_individual_calendar_years=sum(y<2026 for s,y in byyear),
        positive_edges=positive,latest_max_abs_pp=max(endpoint_errors),largest_outlier_gap_pp=max(abs(D(r['difference_pp'])) for r in outliers),
        qqq_annual_max_pp=max(map(abs,funds.values())))
    for k,v in summary.items():close(v,pub['summary'][k],'pp')
    # Fixed benchmark sensitivity. Add only the missing September 2020 adjustment to paths owning QQQ.
    prior=D('266.87');ex=D('267.51');amount=D('.38824');factor=prior/(prior-amount)
    raw=qqq['2020-09-21']/qqq['2020-09-18']
    annual=qqq['2020-12-31']/qqq['2019-12-31']
    adjusted=annual*factor
    reference,lo,hi=refs['QQQ',2020]
    c.must(abs(raw-ex/prior)<D('0.000001') and abs(raw-ex/(prior-amount))>D('.001'),'ex day')
    c.must(lo<=(adjusted-1)*100<=hi,'single dividend gap')
    qinfo=dict(event_local=raw-1,event_price=ex/prior-1,event_previous_close=ex/(prior-amount)-1,
               annual_local=annual-1,annual_if_adjusted=adjusted-1,annual_reported_pct=reference)
    with (c.ORIG/'Accounts.csv').open(encoding='ascii',newline='') as f:
        accounts={(r['strategy'],r['cost'],r['start'],int(r['months'])):r for r in csv.DictReader(f)}
    bucket={m:list(g) for m,g in itertools.groupby(dates,key=lambda d:d[:7])}
    for lab,fee in c.CHARGES.items():
        score={12:[0,0,0],16:[0,0,0]}
        for (strategy,cost,s,n),r in accounts.items():
            if strategy!='qqq' or cost!=lab:continue
            d=bucket[s][0];e=bucket[r['end']][-1]
            actual=D(39999)/(1+fee)*qqq[e]/qqq[d]*(1-fee)-1
            close(actual,r['cash'],'usd')
            proposed=(actual+1)*(factor if d<'2020-09-21'<=e else D(1))-1
            if n==126:qinfo[lab+'_full']=dict(archive=actual,if_adjusted=proposed)
            if n not in score:continue
            drift=D(accounts['drift',lab,s,n]['cash'])
            score[n][0]+=int(drift>actual);score[n][1]+=int(drift>proposed);score[n][2]+=int(actual!=proposed)
        qinfo[lab+'_rolling']=dict(before_after_and_affected=score)
    result=dict(summary=summary,control=qinfo,exceptions=unresolved,
             high_year_mark_bounds=dict(inside=inside,outside=outside,no_interval=unknown),
             cash_checks=totalchecks,comparisons={k:dict(count=len(v),max_error=max(v)) for k,v in errors.items()},
             inputs=c.USED)
    print(c.emit('PublicMatch.json',result))
    print(summary);print(qinfo)
if __name__=='__main__':main()
