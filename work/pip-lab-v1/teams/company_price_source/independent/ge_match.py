"""Independent GE distributed-share sensitivity, all dates and adverse rows. Python 3.12 -B -I -S."""
from pathlib import Path
import sys, csv, json, itertools
from decimal import Decimal as D
H=Path(__file__).resolve().parent
B=H.parent
sys.path.insert(0,str(H))
import replay as c
import ge

def scenario(prices,months,book,label,start,length,omit=()):
    key=dict(start=start,cost=label)
    rate=c.CHARGES[label]
    names=list(months)
    idx=names.index(start)
    cash=prior=peak=D(40000)
    worst=fees=D(0)
    positions={}; active={}; ended=[]; journal=[]
    chips=D(0)
    last=months[names[idx+length-1]][-1]
    def transact(s,qty,d):
        nonlocal fees,cash,turnover,charges,buys,sales,closes,chips
        amount=qty*prices[d][s]
        volume=abs(amount)
        cost=volume*rate+1
        turnover+=volume; fees+=cost; charges+=cost
        cash-=amount+cost
        positions[s]=positions.get(s,D(0))+qty
        lot=active.setdefault(s,dict(**key,strategy='drift',ticker=s,entered=d,buys=0,sales=0,spent=D(0),received=D(0),fees=D(0)))
        lot['fees']+=cost
        if qty>0:
            buys+=1;lot['buys']+=1;lot['spent']+=volume+cost
        else:
            sales+=1;lot['sales']+=1;lot['received']+=volume-cost
            if d==last and s in ('MU','INTC'): chips+=volume*(1-rate)
            if not positions[s]:
                closes+=1
                lot.update(exited=d,net=lot['received']-lot['spent'])
                ended.append(lot)
                del active[s],positions[s]
    for j in range(idx,idx+length):
        m=names[j]; dates=months[m]; prev=months[names[j-1]][-1]
        charges=turnover=D(0);buys=sales=closes=0
        reset=m==start or m.endswith('-01')
        y=m[:4]
        pool=[s for s in book[y] if y+':'+s not in omit]
        dayvals=[]
        if reset:
            total=(cash+sum(q*prices[prev][s] for s,q in positions.items()))/5
            exits={}
            for s,q in positions.items():
                if s not in pool:exits[s]=q
                elif q*prices[prev][s]-total>=25:exits[s]=q-total/prices[prev][s]
            buyidx=3 if exits else 0
        for k,d in enumerate(dates):
            if reset and k==0:
                for s,q in exits.items():transact(s,-q,d)
            if reset and k==buyidx:
                asof=dates[k-1] if k else prev
                target=(cash+sum(q*prices[asof][s] for s,q in positions.items()))/5
                wants={}
                for s in pool:
                    need=target-positions.get(s,0)*prices[asof][s]
                    if need>=25:wants[s]=need
                if wants and cash>len(wants):
                    factor=min(D(1),(cash-len(wants))/sum(wants.values())/(1+rate))
                    for s,need in wants.items():transact(s,need*factor/prices[d][s],d)
            if d==last:
                for s,q in list(positions.items()):transact(s,-q,d)
            c.must(cash>=D('-1e-18'),'overdraft')
            net=cash+sum(q*prices[d][s]*(1-rate)-1 for s,q in positions.items())
            peak=max(peak,net);worst=max(worst,1-net/peak)
            dayvals.append(net)
        journal.append(dict(**key,month=m,opening=prior,closing=net,net=net-prior,fees=charges,
             turnover=turnover,buys=buys,sales=sales,closures=closes,drawdown=worst,
             daily_min=min(dayvals),daily_max=max(dayvals)))
        prior=net
    c.must(not positions and abs(sum(lot['net'] for lot in ended)+40000-cash)<D('1e-18'),'unreconciled')
    return dict(cash=cash,drawdown=worst,fees=fees,closures=len(ended),ledger=ended,journal=journal,chips=chips,end=last[:7])

def main():
    reports,rows,book,quotes=ge.load()
    c.use(H/'ge_match.py')
    c.use(H/'GE.json','5085b434e4f8aacf461aa98cabced75d32b3f7c3ae2b8952528c435cd6a5daa3')
    c.use(B/'Distribution.json','8d4bb7fc4f1ee8a5a5c15b34d00270f72376e34a68d83e79aba28133c1d6e81e')
    dist=json.loads((B/'Distribution.json').read_bytes())
    adv=json.loads(c.use(B/'Adverse.json').read_bytes())
    for f,h in {**dist['inputs'],**adv['inputs']}.items():c.use(c.L/f,h)
    def tab(f,sha):
        with c.use(B/f,sha).open(newline='',encoding='ascii') as fp:return list(csv.DictReader(fp))
    refs=tab('DistributionCases.csv',dist['sha256'])
    adverse={f:tab(f,h) for f,h in adv['outputs'].items()}
    original={(r['cost'],r['start'],int(r['months'])):r for r in reports['Accounts']}
    months={m:list(g) for m,g in itertools.groupby(quotes,key=lambda d:d[:7])}
    calc=ge.combo(rows)
    diffs=[];fracs=[];discrete=0
    def eq(a,b,mode='usd'):
        nonlocal discrete
        if mode=='fixed':
            c.must(str(a)==str(b),'count or label '+str((a,b)))
            discrete+=1
        else:
            v=abs(D(a)-D(str(b)))
            if mode=='usd':
                diffs.append(v);c.must(v<D('0.00001'),'money')
            else:
                fracs.append(v);c.must(v<D('1e-8'),'ratio')
    for a,b in [('gross_combined','price_only_pct'),('low','low_pct'),('high','high_pct'),('META','original_fifth_pct')]:
        eq(calc[a]*100,dist[b],'ratio')
    new={**book,'2025':book['2025'][:2]+['GE']+book['2025'][2:4]}
    c.must(new['2025']==dist['changed_membership'],'wrong roster')
    base={}; windows={};pairs=[]
    for ref in refs:
        s,lab,n=ref['start'],ref['cost'],int(ref['months'])
        r=scenario(quotes,months,new,lab,s,n)
        base[lab,s,n]=r
        before=D(original[lab,s,n]['cash'])
        eq(before,ref['original']);eq(r['cash'],ref['alternative']);eq(r['cash']-before,ref['delta'])
        eq(r['fees'],ref['fees']);eq(r['closures'],ref['full_closures'],'fixed');eq(r['drawdown'],ref['drawdown'],'ratio')
        eq(r['end'],ref['end'],'fixed')
    c.must(len(base)==len(refs)==460,'scenarios')
    for lab in c.CHARGES:
        for n in (12,16):
            goal=40000+n*4000
            starts=sorted(s for m,s,l in base if m==lab and l==n)
            hits=[s for s in starts if base[lab,s,n]['cash']>=goal]
            before=[s for s in starts if D(original[lab,s,n]['cash'])>=goal]
            changes=sum(abs(base[lab,s,n]['cash']-D(original[lab,s,n]['cash']))>=D('0.00001') for s in starts)
            windows[lab+'_'+str(n)]=dict(windows=len(starts),original_hits=before,alternative_hits=hits,changed=changes)
            if n==12:
                pairs.append(dict(cost=lab,consecutive_pairs=len(starts)-12,
                       initial_hits_with_followup=sum(s in hits for s in starts[:-12]),
                       repeats=sum(s in hits and t in hits for s,t in zip(starts,starts[12:])),
                       unavailable_after_hit=sum(s in hits for s in starts[-12:])))
    c.must(windows==dist['counts'] and pairs==adv['repeat'],'windows')
    omitted={}; checked_omissions=set()
    for r in adverse['Adverse.csv']:
        s,lab=r['start'],r['cost']; n=16 if s=='2025-03' else 12
        a=base[lab,s,n]
        high=max(a['ledger'],key=lambda l:l['net']);low=min(a['ledger'],key=lambda l:l['net'])
        worst=min(a['journal'],key=lambda l:l['net'])
        goal=40000+n*4000
        quarter=a['cash']-a['journal'][-4]['closing']
        eq(a['cash'],r['cash']);eq(goal,r['goal']);eq(a['drawdown'],r['drawdown'],'ratio')
        eq(quarter,r['last_quarter_gain']);eq(100*quarter/(a['cash']-40000),r['last_quarter_share_pct'],'ratio')
        eq(worst['month'],r['worst_month'],'fixed');eq(worst['net'],r['worst_net'])
        eq(sum(j['net']<0 for j in a['journal']),r['losing'],'fixed')
        eq(sum(j['net']>=4000 for j in a['journal']),r['gains_4000'],'fixed')
        eq(len(a['ledger']),r['closures'],'fixed')
        eq(high['ticker'],r['best'],'fixed');eq(high['net'],r['best_net'])
        eq(low['ticker'],r['worst'],'fixed');eq(low['net'],r['weakest_net'])
        eq(100*(a['cash']-goal)/a['chips'],r['chip_down_to_goal_pct'],'ratio')
        for j in a['journal']:
            m=next(t for t in adverse['AlternateMonths.csv'] if t['cost']==lab and t['start']==s and t['month']==j['month'])
            for k in ('opening','closing','net','fees','turnover','daily_min','daily_max'):eq(j[k],m[k])
            for k in ('buys','sales','closures'):eq(j[k],m[k],'fixed')
            eq(j['drawdown'],m['drawdown'],'ratio')
        for lot in a['ledger']:
            e=next(t for t in adverse['AlternateLots.csv'] if t['cost']==lab and t['start']==s and t['ticker']==lot['ticker'])
            for k in lot:eq(lot[k],e[k],'usd' if k in ('net','spent','received','fees') else 'fixed')
        for skipped in [f'{yr}:{name}' for yr in ('2025','2026') for name in new[yr]]+['2026:MU+2026:INTC']:
            alt=scenario(quotes,months,new,lab,s,n,skipped.split('+'))
            o=next(t for t in adverse['AlternateOmissions.csv'] if t['cost']==lab and t['start']==s and t['removed']==skipped)
            eq(alt['cash'],o['cash']);eq(alt['cash']-a['cash'],o['delta']);eq(alt['cash']>=goal,o['hit'],'fixed')
            checked_omissions.add((lab,s,skipped))
            if '2026:MU' in skipped or skipped=='2026:INTC':omitted[lab+'_'+s+'_'+skipped]=alt['cash']
    c.must(len(checked_omissions)==len(adverse['AlternateOmissions.csv'])==44,'omissions')
    result=dict(checked_dollars=len(diffs),max_dollar_error=max(diffs),checked_fraction_or_pp=len(fracs),
        max_fraction_or_pp_error=max(fracs),discrete_checks=discrete,distribution_cases=len(refs),
        adverse_rows={k:len(t) for k,t in adverse.items()},semiconductor_omissions=omitted,
        frequency=windows,followup=pairs,inputs=c.USED)
    print(c.emit('GEMatched.json',result));print({k:v for k,v in result.items() if k not in ('inputs','semiconductor_omissions')})
if __name__=='__main__':main()
