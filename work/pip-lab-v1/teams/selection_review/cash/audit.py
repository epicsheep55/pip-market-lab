"""Independent, offline PIP-30/31 audit. Standard library, Python 3.12, no engine imports."""
import calendar,csv,hashlib,itertools,json,math,struct
from datetime import datetime,UTC
from collections import Counter,defaultdict
from decimal import Decimal,ROUND_CEILING
from fractions import Fraction
from pathlib import Path

DIR=Path(__file__).resolve().parent
LAB=DIR.parents[2]
RUN=LAB/'round2b'
OUT=RUN/'r01'
PIN='5ac58f8d8a5793cc24c6da6b0f23cd46cc1b58baeb8fdec22023326dd43d5f64'
EARLIER='a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
M=1_000_000
SEED=8*M
GROUPS={'majors':('2024-08',24),'solana':('2025-01',23)}
COSTS={'standard':(20,3100),'stress':(50,6200),'lower':(10,310)}
DIVISIONS=['no_split','immediate','delayed','marginal20','example_fit']
POLICIES=['cash','fixed','leader','positive','resilient','proof','retire','exclude']
HOLDS=[None,24,12,24,12,48,12,24,24,12,96,24,24,96]
LENS=['frozen','rational_prices','extra_15bp_exit','stops_one_percent_worse','stop_hour_low']
def js(p):return json.loads(p.read_bytes())
def digest(blob):return hashlib.sha256(blob).hexdigest()
def sha(p):return digest(p.read_bytes())
def canon(o):return (json.dumps(o,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def files():
    assert sha(RUN/'Protocol.json')==PIN and sha(LAB/'protocol.json')==EARLIER
    plan=js(RUN/'Protocol.json')
    d=plan['design']
    assert d['parent']==EARLIER and d['seed']==SEED and d['policy']==POLICIES and d['splits']==DIVISIONS
    assert d['scenarios']==[[k,*v] for k,v in COSTS.items()]
    for f,h in d['check'].items(): assert sha(RUN/f)==h
    r1=js(LAB/'protocol.json')['data']
    assert r1['hours']==HOLDS[1:13] and sha(LAB/'teams/mood/daily.csv')==r1['mood']
    for g in GROUPS:
        for suffix,h in r1['sources'][g].items(): assert sha(LAB/'inputs'/(g+'.'+suffix))==h
    for f,h in r1['rules'].items(): assert sha(LAB/'engine'/f)==h
    receipt=js(OUT/'receipt.json')
    assert receipt['protocol']==PIN and receipt['started']>plan['time_ns']
    assert sorted(x['worker'] for x in receipt['workers'])==list(range(1,13))
    for w in receipt['workers']:
        assert sha(OUT/('arm-%02d.json'%w['worker']))==w['sha']
    assert sha(OUT/'results.json')==receipt['output']
    return {'round2b_protocol':PIN,'round1_protocol':EARLIER,'r01_receipt':sha(OUT/'receipt.json'),'r01_results':receipt['output']}

def months(group):
    ym,n=GROUPS[group]
    y,m=map(int,ym.split('-'))
    start=(y*12+m-1)
    return [f'{k//12}-{k%12+1:02}' for k in range(start,start+n+1)]
def ts(ym):return int(datetime.fromisoformat(ym+'-01T00:00:00+00:00').timestamp())
def format_time(t):return datetime.fromtimestamp(t,UTC).isoformat()

def reserve(method,high):
    if method=='no_split':return 0
    if method in ('immediate','delayed'):
        floor=(8 if method=='immediate' else 16)*M
        if high<floor:return 0
        return int((Decimal(high)-Decimal(floor*high).sqrt()).to_integral_value(rounding=ROUND_CEILING))
    excess=max(0,high-16*M)
    if method=='marginal20':return (4*excess+4)//5
    assert method=='example_fit'
    return (25*min(excess,84*M)+41)//42+(17*max(0,high-100*M)+17)//18

def ticket(growth,fee):
    # Explicitly enumerate legal whole-cent principal amounts.
    for p in range(620000,419999,-10000):
        if 10*(p+2*fee)<=growth and p+2*fee<=820000:return p
    return 0

def realized(principal,ratio,scheme):
    bp,fixed=COSTS[scheme]
    if isinstance(ratio,Fraction):
        numerator=ratio.numerator*principal
        gross=numerator//ratio.denominator
        after=numerator*(10000-bp)**2//(10000**2*ratio.denominator)
    else:
        # Match the archived floating-point precision, with a second rational pass.
        gross=int(principal*ratio)
        after=int((principal*((10000-bp)/10000)**2)*ratio)
    costs=gross-after+fixed+fixed
    return gross-principal-costs,costs

def qualifying(block):
    prices=[c[3] for c in block]
    if 0 in prices:return None
    end=prices[-1]
    returns=[end/prices[i]-1 for i in (166,161,143,95,0)]
    spike=end/max(r[1] for r in block[143:167])-1
    volume=sum(r[4] for r in block[162:])
    reference=sum(r[4] for r in block[138:162])
    if not volume or not reference:return None
    buy=sum(r[6] for r in block[162:])/volume
    changes=[b-a for a,b in itertools.pairwise(prices[153:])]
    abs_moves=sum(map(abs,changes))
    rsi=sum(v for v in changes if v>0)/abs_moves if abs_moves else .5
    average=math.fsum(prices[144:])/24
    std=math.sqrt(math.fsum((p-average)**2 for p in prices[144:])/24)
    z=(end-average)/std if std else 0.
    gap=(math.fsum(prices[160:])/8)/average-1
    prev=(math.fsum(prices[159:167])/8)/(math.fsum(prices[143:167])/24)-1
    noise=math.fsum(abs(bar[3]/bar[0]-1) for bar in block[120:144])/24
    return (*returns,spike,4*volume/reference,buy,rsi,z,gap,prev,noise)

def select_all(feats,mood,assets):
    candidates=defaultdict(list)
    eligible=[j for j,f in enumerate(feats) if f is not None]
    if len(eligible)>=4:
        advancing=sum(feats[j][2]>0 for j in eligible)
        n=len(eligible)
        for j in eligible:
            hour,six,day,three,week,breakout,vol,pressure,rsi,z,gap,prev,noise=feats[j]
            def offer(i,points):
                candidates[i].append((-points,assets[j],j))
            if day>0 and six>0:
                offer(1,day)
                if 5*advancing>=3*n:offer(11,day)
            if six<-.015 and hour>0 and week>0:offer(2,-six)
            if breakout>0 and vol>1.25:offer(3,breakout)
            if six>0 and vol>=1.2 and pressure>.54:offer(4,pressure)
            if assets[j][:-4] in ('BNB','BTC','ETH','SOL') and week>0 and day>=0:offer(5,week)
            if .005<six<.1 and vol>=2:offer(6,vol)
            if prev<=0 and gap>0 and .5<rsi<.8:offer(7,gap)
            if mood is not None and mood<=35 and hour>0 and day<0:offer(8,-day)
            if rsi<.4 and z<=-1.75:
                offer(9,-z)
                if z< -1.75 and 5*advancing<=2*n:offer(11,-z)
            if week>0 and three>0:
                offer(10,week+three/2)
                if assets[j]!='ZECUSDT' and sum(assets[k]!='ZECUSDT' for k in eligible)>=4:
                    offer(13,week+three/2)
            if pressure>.5 and noise<.004 and breakout>0 and vol>1.5:offer(12,breakout/(noise+.0001))
    return {i:min(rank)[-1] for i,rank in candidates.items()}

class Market:
    def __init__(self,group):
        self.g=group
        md=js(LAB/'inputs'/(group+'.json'))
        self.a=md['symbols']
        self.base=md['start']
        self.n=md['hours']
        self.solid=self.a.index('SOLUSDT' if group=='majors' else 'SOLUSDC')
        bars=struct.iter_unpack('<7d',(LAB/'inputs'/(group+'.bin')).read_bytes())
        self.bars=[list(itertools.islice(bars,self.n)) for s in self.a]
        assert next(bars,None) is None and self.n*3600+self.base==md['end']
        moods={int(x['t']):int(x['value']) for x in csv.DictReader((LAB/'teams/mood/daily.csv').read_text().splitlines())}
        self.cutoffs=months(group)
        self.bounds={m:(self.index(m),self.index(e)) for m,e in itertools.pairwise(self.cutoffs)}
        self.ids=range(1,14 if group=='majors' else 13)
        self.choices={}
        for h in range(168,self.n,6):
            t=self.clock(h)
            stats=[qualifying(v[h-168:h]) for v in self.bars]
            self.choices[h]=select_all(stats,moods.get(t-t%86400-86400),self.a)
    def clock(self,h):return self.base+h*3600
    def index(self,ym):return (ts(ym)-self.base)//3600
    def sol(self,begin,end,scheme):
        q=self.bars[self.solid]
        buy,sell=q[begin+1][0],q[end-1][0]
        return realized(620000,sell/buy,scheme)[0] if min(buy,sell)>0 else None

def trigger(book,j,open_h,term,mode):
    data=book.bars[j]
    end=open_h+term
    buy=data[open_h][0]
    if buy==0:return ('no_entry',open_h,None)
    k=next((w for w in range(open_h,end) if data[w][0]==0 or data[w][2]<=buy*.85),end)
    sell=data[k][0]
    if sell==0:return ('unpriced',k,None)
    reason='time' if k==end else 'stop'
    use_stop=reason=='stop'
    if mode=='rational_prices':
        ratio=Fraction(str(sell))/Fraction(str(buy))
        if use_stop:ratio=min(ratio,Fraction(17,20))
    else:
        ratio=sell/buy
        if use_stop:ratio=min(ratio,.85)
        if mode=='extra_15bp_exit':ratio*=.9985
        if mode=='stop_hour_low' and use_stop:ratio=data[k][2]/buy
        if mode=='stops_one_percent_worse' and use_stop:ratio*=.99
    return (reason,k,ratio)

class Book:
    def __init__(self,method,case,mode='frozen'):
        self.method=method
        self.case=case
        self.fee=COSTS[case][1]
        self.mode=mode
        self.free=SEED
        self.core=0
        self.peak=SEED
        self.dd=0
        self.log=[]
        self.gap=None
        self.events=Counter()
        self.monthly=[]
        self.free_if_unresolved=None
    def month(self,market,ym,arm,training=False):
        assert not self.gap
        times=market.clock
        begin,finish=market.bounds[ym]
        first=len(self.log)
        start=self.free+self.core
        busy_until=-1
        counts=Counter()
        if arm is None:
            counts['cash_month']=1
        else:
            term=HOLDS[arm]
            for h in range(begin,finish,6):
                if training:counts['reviews']+=1
                j=market.choices[h].get(arm)
                if j is None:continue
                counts['signals']+=1
                if h<=busy_until:
                    counts['overlap']+=1
                    continue
                opening=h+1
                if opening+term>=finish:
                    counts['window_end' if training else 'month_end']+=1
                    continue
                wager=ticket(self.free,self.fee)
                if wager==0:
                    counts['too_small']+=1
                    continue
                reason,exit_h,ratio=trigger(market,j,opening,term,self.mode)
                counts[reason]+=1
                if reason=='no_entry':continue
                security=market.a[j]
                if reason=='unpriced':
                    if training:
                        self.gap={'decision':times(h),'asset':security,'size':wager,'entry':times(opening),'unknown':times(exit_h)}
                    else:
                        self.gap={'symbol':security,'month':ym,'entry':times(opening),'ticket':wager,'unknown':times(exit_h)}
                    self.free_if_unresolved=self.free-wager-2*self.fee
                    break
                assert self.free>=10*(wager+2*self.fee) and wager+2*self.fee<=820000
                change,expense=realized(wager,ratio,self.case)
                self.free+=change
                total=self.core+self.free
                if total>self.peak:
                    self.peak=total
                    lock=reserve(self.method,total)-self.core
                    assert 0<=lock<=max(change,0)
                    self.free-=lock
                    self.core+=lock
                assert 0<=self.core<=total and self.free+self.core==total
                self.dd=max(self.dd,self.peak-total)
                assert (not self.log or self.log[-1][3]<times(h)) and opening<=exit_h<finish
                prefix=[times(h),security,times(opening),times(exit_h),reason]
                if training:
                    self.log.append(prefix+[wager,round(ratio,12),change,total])
                else:
                    self.log.append(prefix+[arm,wager,change,total,self.core,expense])
                busy_until=exit_h
        self.events.update(counts)
        self.monthly.append({'month':ym,'arm':arm,'net':None if self.gap else self.free+self.core-start,
            'closes':len(self.log)-first,'settled':self.free+self.core,'held':self.core,'audit':dict(counts)})
    def training(self,market,ym,arm):
        self.month(market,ym,arm,True)
        delta=[row[7] for row in self.log]
        assert sum(delta)==self.free-SEED
        return {'n':len(delta),'draw':self.dd,'wins':sum(p>0 for p in delta),'closed_net':sum(delta),
            'net':sum(delta) if not self.gap else None,'best':max([0]+delta),'hold_sol':market.sol(*market.bounds[ym],self.case),
            'unresolved':self.gap,'audit':dict(self.events),'hash':digest(canon(self.log))}
    def finish(self,policy):
        delta=[x[7] for x in self.log]
        done=[e['net'] for e in self.monthly if e['net'] is not None]
        net=sum(delta)
        assert net==self.free+self.core-SEED
        if not self.gap:assert net==sum(done)
        return {'policy':policy,'scenario':self.case,'division':self.method,'net':None if self.gap else net,
            'closed_net':net,'closes':len(delta),'winners':sum(p>0 for p in delta),'month_count':len(done),
            'skip':self.events['cash_month'],'active':sum(x['closes']>0 for x in self.monthly),
            'cost':sum(x[10] for x in self.log),'settled_high':self.peak,'locked':self.core,'draw':self.dd,
            'without_trade':None if self.gap else net-max(delta+[0]),'without_month':None if self.gap else net-max(done+[0]),
            'first_gap':self.gap,'events':dict(self.events),'reports':self.monthly,'trades':self.log}

def checked_training(market):
    data={}
    counts=Counter()
    for arm in market.ids:
        k=10 if arm==13 else arm
        ref=js(OUT/('arm-%02d.json'%k))
        assert ref['policy']==PIN and ref['id']==k
        target=ref['baskets'][market.g][1 if arm==13 else 0]
        picks=[[h,decisions.get(arm)] for h,decisions in market.choices.items()]
        assert picks==target['picks'],(market.g,arm,'selection mismatch')
        counts['compared_arm_decisions']+=len(picks)
        data[arm]={}
        for month,successor in itertools.pairwise(market.cutoffs):
            line={}
            for scheme in COSTS:
                row=Book('no_split',scheme).training(market,month,arm)
                counts['monthly_rehearsals']+=1
                counts['training_closes']+=row['n']
                counts['unknown_training_exits']+=row['net'] is None
                line[scheme]=row
            data[arm][month]=line
            expected=target['history'][len(data[arm])-1]
            assert {'start':month,'end':successor,'values':line}==expected,(market.g,arm,month,'monthly reconstruction mismatch',line,expected)
        assert len(data[arm])==len(target['history'])
    return data,dict(counts)

def complete_sum(xs):
    return None if None in xs else sum(xs)
def scores(six):
    assert len(six)==6
    nr=[x['standard'] for x in six]
    complete=complete_sum([q['net'] for q in nr])
    losses=complete_sum([x['stress']['net'] for x in six])
    return {'n':sum(x['n'] for x in nr),'net':complete,'stress':losses,'latest':nr[-1]['net'],
            'sol':complete_sum([x['hold_sol'] for x in nr]),
            'winning':sum((x['net'] or 0)>0 for x in nr),
            'omitted':None if complete is None else complete-max(x['best'] for x in nr)}
def choose(score,previous,group):
    ordered=sorted([i for i,v in score.items() if v['n'] and v['net'] is not None],
                   key=lambda i:(-score[i]['net'],i))
    pos=[i for i in ordered if score[i]['net']>0]
    robust=[i for i in pos if score[i]['winning']>2 and score[i]['omitted']>0 and (score[i]['stress'] or 0)>0]
    proof=[i for i in robust if score[i]['n']>=100 and score[i]['sol'] is not None and score[i]['net']>score[i]['sol']]
    retired=previous if previous and (score[previous]['latest'] or 0)<0 else None
    inspect=lambda order:next(iter(order),None)
    strategy={'cash':None,'fixed':10,'leader':inspect(ordered),'positive':inspect(pos),
        'resilient':inspect(robust),'proof':inspect(proof),'retire':inspect(i for i in pos if i!=retired)}
    if group=='majors':strategy['exclude']=13
    return strategy,retired
def calendar_plan(book,history):
    plan=[]
    for ix in range(6,len(book.cutoffs)-1):
        window=book.cutoffs[ix-6:ix]
        current,nextmonth=book.cutoffs[ix:ix+2]
        estimate={k:scores([history[k][t] for t in window]) for k in range(1,13)}
        selected,banned=choose(estimate,plan[-1]['decision']['retire'] if plan else None,book.g)
        plan.append({'asof':current,'earliest':window[0],'end':nextmonth,'decision':selected,
            'rank':{str(k):v for k,v in estimate.items()},'blocked':banned})
    return plan

def account(market,calendar,policy,scheme,split,mode='frozen'):
    cash=Book(split,scheme,mode)
    for month in calendar:
        cash.month(market,month['asof'],month['decision'][policy])
        if cash.gap:break
    return cash.finish(policy),cash.free_if_unresolved

def gates(model,sol):
    decisions={}
    for policy,case,method in model:
        if case!='standard' or method!='no_split':continue
        row=model[policy,case,method]
        net=row['net']
        stress=model[policy,'stress',method]['net']
        bench={p:model[p,case,method]['net'] for p in ('cash','fixed','leader','positive')}
        bench['sol']=sol['standard']
        gaps={p:None if v is None or net is None else net-v for p,v in bench.items()}
        tests={'complete':net is not None and stress is not None,'history':row['closes']>=100,
              'beats_cash':(gaps['cash'] or 0)>0,'beats_sol':(gaps['sol'] or 0)>0,'beats_fixed':(gaps['fixed'] or 0)>0,
              'omit_best':(row['without_trade'] or 0)>0,'omit_month':(row['without_month'] or 0)>0,
              'resilient':(stress or 0)>0}
        decisions[policy]={'vs':gaps,'tests':tests,'research_only':all(tests.values())}
    return decisions

def hashout(obj):return digest(canon(obj))
def run():
    hashes=files()
    doc=js(OUT/'results.json')
    assert doc['protocol']==PIN
    recomputed={'protocol':PIN,'outcome':{},'research_shortlist':[]}
    summary={'hashes':hashes,'scope':'Offline. Integer microdollars, UTC, exploratory reused history. Independent implementation without engine imports.',
             'group':{},'lenses':LENS}
    lines=[]
    for g in GROUPS:
        raw=doc['outcome'][g]
        market=Market(g)
        sessions,counts=checked_training(market)
        plan=calendar_plan(market,sessions)
        assert plan==raw['months']
        counts.update(evaluation_dates=len(plan),votes=len(plan)*len(plan[0]['decision']),arm_windows=12*len(plan))
        starts=market.index(plan[0]['asof'])
        ends=market.index(plan[-1]['end'])
        sol={fee:market.sol(starts,ends,fee) for fee in COSTS}
        bounds=[market.clock(starts+1),market.clock(ends-1)]
        assert sol==raw['sol'] and bounds==raw['sol_bounds']
        model={}
        risk=Counter()
        amounts=Counter()
        rows_by_policy={}
        strongest=[]
        summary['group'][g]={'counts':counts,'single_SOL':sol,'SOL_range':list(map(format_time,bounds))}
        targets={(a['policy'],a['scenario'],a['division']):a for a in raw['portfolios']}
        for key in itertools.product(plan[0]['decision'],COSTS,DIVISIONS):
            policy,fee,split=key
            row,available=account(market,plan,*key)
            expected=targets[key]
            assert row==expected,(g,key,[(k,str(row[k])[:350],str(expected[k])[:350]) for k in row if row[k]!=expected[k]])
            model[key]=row
            counts['portfolios']=len(model)
            for tag,val in [('closed_rows',row['closes']),('monthly_reports',len(row['reports'])),('unresolved',int(row['net'] is None)),
                            ('cash_only',int(row['closes']==0 and row['net']==0)),('standard_nonempty',fee=='standard' and row['closes']>0),
                            ('reserve_positive',row['locked']>0),('threshold_16',row['settled_high']>=16*M),
                            ('under_sized',row['events'].get('too_small',0))]:
                counts[tag]=counts.get(tag,0)+val
            amounts.update(v[6] for v in row['trades'])
            variants={}
            for alt in LENS[1:]:
                other,free=account(market,plan,*key,mode=alt)
                if alt=='rational_prices':
                    risk['rational_net_mismatch']+=other['net']!=row['net']
                    risk['rational_cost_mismatch']+=other['cost']!=row['cost']
                    risk['rational_sale_mismatch']+=sum(x[7]!=y[7] for x,y in zip(other['trades'],row['trades']))
                variants[alt]={'net':other['net'],'closed_net':other['closed_net'],'trades':other['closes'],
                        'peak':other['settled_high'],'locked':other['locked'],'draw':other['draw'],
                        'expense':other['cost'],'open':other['first_gap'] is not None}
            line={'basket':g,'policy':policy,'fee':fee,'division':split,'account_sha256':hashout(row),
                  'status':'missing_exit' if row['first_gap'] else 'complete','total_net':row['net'],'closed_net':row['closed_net'],
                  'closes':row['closes'],'cost':row['cost'],'settled_peak':row['settled_high'],'locked':row['locked'],
                  'settled_growth':SEED+row['closed_net']-row['locked'] if not row['first_gap'] else None,
                  'growth_after_pending_ticket_and_both_fees':available,'draw':row['draw'],'fully_valued_months':row['month_count'],
                  'idle_choices':row['skip'],'without_best_trade':row['without_trade'],'without_best_month':row['without_month']}
            for lens,v in variants.items():
                for item,x in v.items():line[lens+'_'+item]=x
            lines.append(line)
            if split=='no_split' and fee=='standard':
                rows_by_policy[policy]={'n':row['closes'],'net':row['net'],'known_net_before_open':row['closed_net'] if row['first_gap'] else None,
                   'pending':row['first_gap'],'uncommitted_growth':available,
                   'best_trade':max(row['trades'],key=lambda x:x[7],default=None),'sensitivities':variants}
            if split=='no_split' and fee=='standard' and policy=='fixed':
                strongest=[{'symbol':v[1],'entry_utc':format_time(v[2]),'exit_utc':format_time(v[3]),'net':v[7]} for v in sorted(row['trades'],key=lambda x:-x[7])[:3]]
        report=gates(model,sol)
        assert report==raw['tests']
        data={'basket':g,'sol':sol,'sol_bounds':bounds,'months':plan,'portfolios':list(model.values()),'tests':report}
        assert data==raw and len(model)==len(targets)
        # Original serializer sorts integer arm IDs numerically before JSON converts them to strings.
        for month in data['months']:
            month['rank']={int(key):v for key,v in month['rank'].items()}
        recomputed['outcome'][g]=data
        affected=[]
        for (policy,fee,split),portfolio in model.items():
            if split=='no_split':continue
            default=model[policy,fee,'no_split']
            differing=sum(a[6]!=b[6] for a,b in zip(default['trades'],portfolio['trades']))
            if differing or portfolio['net']!=default['net']:
                affected.append({'policy':policy,'fee':fee,'split':split,'changed_tickets':differing,'base':default['net'],'split_net':portfolio['net']})
        summary['group'][g].update({'rational_variance':dict(risk),'principal_frequencies':dict(amounts),'sizing_effect':affected,
             'max_peak':max(q['settled_high'] for q in model.values()),'max_core':max(q['locked'] for q in model.values()),
             'standard_no_split':rows_by_policy,'top_fixed_sales':strongest,'gate_checks':report})
        print(g,counts,dict(risk),affected,flush=True)
        del market
    recomputed['research_shortlist']=[p for p in POLICIES[:-1] if all(recomputed['outcome'][g]['tests'][p]['research_only'] for g in GROUPS)]
    rebuilt=canon(recomputed)
    frozen=(OUT/'results.json').read_bytes()
    if rebuilt!=frozen:
        dif=next((ix for ix,(a,b) in enumerate(zip(rebuilt,frozen)) if a!=b),min(len(rebuilt),len(frozen)))
        raise AssertionError((len(rebuilt),len(frozen),dif,rebuilt[dif-80:dif+120],frozen[dif-80:dif+120]))
    assert len(lines)==225
    with (DIR/'accounts.csv').open('w',newline='',encoding='ascii') as f:
        out=csv.DictWriter(f,fieldnames=list(lines[0]),lineterminator='\n')
        out.writeheader()
        out.writerows(lines)
    summary['matched_result_sha256']=hashout(recomputed)
    summary['research_shortlist']=recomputed['research_shortlist']
    summary['totals']={key:sum(summary['group'][g]['counts'][key] for g in GROUPS) for key in summary['group']['majors']['counts']}
    summary['totals']['sensitivity_account_replays']=len(lines)*(len(LENS)-1)
    summary['accounts_csv_sha256']=sha(DIR/'accounts.csv')
    summary['source_sha256']=sha(Path(__file__).resolve())
    (DIR/'receipt.json').write_bytes((json.dumps(summary,indent=2)+'\n').encode())
    print(summary['totals'],summary['matched_result_sha256'])
if __name__=='__main__':
    run()

