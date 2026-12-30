"""PIP-20. Offline, sequential, single-account paths on the already inspected R1 tape."""
from seal import D, LAB, check, sha
from datetime import datetime, UTC, timedelta
from calendar import monthrange
from math import floor, ceil
from collections import Counter
from statistics import median
from bisect import bisect_left
from array import array
import csv, sys, json, hashlib

PIN='26d41b7394d520ae1c68be820942666e97b9b4997fb9a9d0699c3cb81c9a613a'
OPEN=datetime(2024,8,1,tzinfo=UTC)
END=datetime(2026,8,1,tzinfo=UTC)
BEGIN=int(OPEN.timestamp())
LAST=int(END.timestamp())
TERMS={'standard':(20,3100),'stress':(50,6200),'lower':(10,310)}
CASH=8_000_000
HOUR=3600
def stamp(t):
    return datetime.fromtimestamp(t,UTC).isoformat()
def write_json(p,x):
    p.write_bytes((json.dumps(x,indent=2,allow_nan=False)+'\n').encode())
def csvout(path,fields,rows):
    with path.open('w',encoding='ascii',newline='') as f:
        out=csv.writer(f,lineterminator='\n')
        out.writerow(fields)
        out.writerows(rows)
def advance(dt,months):
    y,m=divmod(dt.year*12+dt.month-1+months,12)
    return dt.replace(year=y,month=m+1,day=min(dt.day,monthrange(y,m+1)[1]))
def bounds(start,end):
    hours=int((end-start).total_seconds()//3600)
    # A decision at h schedules a close at h+97. The next free grid point is h+102.
    latest=(hours-98)//6*6
    return {'input_hours':hours,'last_permitted_review_hour':latest,
            'scheduled_capacity':max(0,1+latest//102),
            'minimum_early_stops_for_100':max(0,ceil((99*102-latest)/96))}
def cadence():
    spans={}
    for a,b in [(OPEN,END), (advance(OPEN,12),advance(OPEN,18)), (advance(OPEN,18),END),
                (advance(OPEN,16),advance(OPEN,22)), (advance(OPEN,22),advance(OPEN,28))]:
        spans[a.strftime('%Y-%m')+' to '+b.strftime('%Y-%m')]=bounds(a,b)
    return {'first_decision_hour':0,'exit_offset':97,'earliest_next_ordinary_review':102,
            'earliest_100th_ordinary_close_elapsed_hours':99*102+97,
            'minimum_full_hours':99*102+98,'required_prior_warmup_hours':168,
            'earliest_100th_ordinary_close':stamp(BEGIN+10195*3600),'spans_exclusive_end':spans}

class Tape:
    def __init__(self):
        assert check()==PIN
        p=LAB/'inputs'
        md=json.loads((p/'majors.json').read_bytes())
        assert md['end']==LAST and md['symbols']==sorted(md['symbols']) and md['hours']==18264
        self.symbols=md['symbols']
        self.offset=(BEGIN-md['start'])//HOUR
        self.data=array('d')
        with (p/'majors.bin').open('rb') as f:
            self.data.fromfile(f,7*md['hours']*7)
        if sys.byteorder!='little':
            self.data.byteswap()
        self.indices={s:(k*md['hours']+self.offset)*7 for k,s in enumerate(self.symbols)}
        self.feed=[]
        with (p/'majors.jsonl').open('r',encoding='ascii') as f:
            for line in f:
                i,_,values=json.loads(line)
                step=i-self.offset
                if step<0: continue
                assert step==6*len(self.feed) and all(v is not None for v in values)
                # All seven full-history records exist at every in-study review.
                # Omitting one keeps six eligible, above the original minimum.
                ranks=sorted([(v[4]+v[3]/2,s) for s,v in zip(self.symbols,values) if v[3]>0 and v[4]>0],key=lambda e:(-e[0],e[1]))
                self.feed.append((step,[s for score,s in ranks]))
        assert len(self.feed)==(LAST-BEGIN)//(6*HOUR)
        self.limit=(LAST-BEGIN)//HOUR
    def at(self,sym,step,col=0):
        assert 0<=step<self.limit and col in (0,2)
        return self.data[self.indices[sym]+step*7+col]

def size(cash,fee):
    reserve=min(cash//10,820000)
    amount=10000*min(62,(reserve-2*fee)//10000)
    return amount if amount>=420000 else 0
def pnl(principal,multiple,term):
    bp,fee=TERMS[term]
    return floor(principal*((10000-bp)/10000)**2*multiple)-principal-2*fee
def exit_mark(tape,sym,entry,stops=True,stop_adjustment=1.):
    end=entry+96
    buy=tape.at(sym,entry)
    if buy<=0:
        return 'no_entry',entry,0.
    for hour in range(entry,end):
        opening=tape.at(sym,hour)
        if opening<=0: return 'unpriced',hour,0.
        if stops and tape.at(sym,hour,2)<=buy*.85:
            return 'stop',hour,min(.85,opening/buy)*stop_adjustment
    sold=tape.at(sym,end)
    if sold<=0: return 'unpriced',end,0.
    return 'time',end,sold/buy
def pseudo(seed,t,s):
    return hashlib.sha256(f'PIP20|{seed}|{t}|{s}'.encode('ascii')).digest()
def simulate(tape,omit,term='standard',delay=1,stops=True,stop_adjustment=1.,seed=None):
    cash=CASH
    free=0
    trades=[]
    singles=0
    decisions=Counter()
    clock=lambda step:BEGIN+step*HOUR
    for step,ordered in tape.feed:
        decisions['reviews']+=1
        if not ordered: continue
        if omit:
            ordered=[s for s in ordered if s!='ZECUSDT']
            if not ordered: continue
        decisions['signals']+=1
        if step<free:
            decisions['overlap']+=1
            continue
        a=step+delay
        if a+96>=tape.limit:
            decisions['window_end']+=1
            continue
        size_usd=size(cash,TERMS[term][1])
        if not size_usd:
            decisions['too_small']+=1
            continue
        sym=ordered[0] if seed is None else min(ordered,key=lambda x:(pseudo(seed,clock(step),x),x))
        why,k,m=exit_mark(tape,sym,a,stops,stop_adjustment)
        decisions[why]+=1
        if why=='no_entry': continue
        if why=='unpriced':
            raise ValueError('Unknown exit. Halted without scoring.')
        singles+=len(ordered)==1
        gain=pnl(size_usd,m,term)
        cash+=gain
        free=k+1
        trades.append([clock(step),sym,clock(a),clock(k),why,size_usd,round(m,12),gain,cash])
    return trades,dict(decisions),singles

def dd(rows):
    peak=CASH
    peak_at=BEGIN
    worst=0
    rate=0
    dates=[BEGIN,BEGIN]
    pdates=dates
    for r in rows:
        if r[8]>peak:
            peak,peak_at=r[8],r[3]
        decline=peak-r[8]
        if decline>worst:
            worst=decline
            dates=[peak_at,r[3]]
        if decline/peak>rate:
            rate=decline/peak
            pdates=[peak_at,r[3]]
    return {'absolute':worst,'absolute_peak_trough_utc':list(map(stamp,dates)),
            'fraction':rate,'fraction_peak_trough_utc':list(map(stamp,pdates))}
def attribution(rows,group,keys):
    totals=dict.fromkeys(keys,0)
    for row in rows:
        totals[group(row)]+=row[7]
    best=max(totals,key=totals.get)
    amount=totals[best]
    net=sum(totals.values())
    positives=sum(t for t in totals.values() if t>0)
    return {'best':best,'amount':amount,'share_of_net':amount/net if net>0 else None,
            'share_of_positive_group_totals':amount/positives if positives else None,
            'net_excluding_group_no_replacement':net-amount,'all':totals}
def rolling(rows):
    settlements=[r[3] for r in rows]
    assert settlements==sorted(settlements)
    sums=[0]
    for row in rows: sums.append(row[7]+sums[-1])
    results=[]
    start=OPEN
    while (end:=advance(start,6))<=END:
        i,j=[bisect_left(settlements,int(t.timestamp())) for t in (start,end)]
        results.append((start.date().isoformat(),end.date().isoformat(),j-i,sums[j]-sums[i]))
        start+=timedelta(days=1)
    return results
def rolling_stats(seq):
    worst=min(seq,key=lambda window:window[3])
    return {'intervals':len(seq),'negative':sum(r[3]<0 for r in seq),
            'worst':dict(zip(('start_utc','end_exclusive_utc','closes','net'),worst))}

def profile(rows,audit,singles,symbols):
    net=sum(r[7] for r in rows)
    if rows: assert rows[-1][-1]==CASH+net and len(rows)==len({r[2] for r in rows})
    assert all(a[3]<b[0] for a,b in zip(rows,rows[1:]))
    last=-1
    disjoint=0
    for r in rows:
        if r[0]-168*HOUR>last:
            disjoint+=1
            last=r[3]
    rolling_days=rolling(rows)
    aligned=[item for item in rolling_days if item[0].endswith('-01')]
    assert len(aligned)==19
    maxrow=max(rows,key=lambda r:r[7])
    return {'net':net,'ending':net+CASH,'closed_positions':len(rows),'nonoverlap_history_through_exit':disjoint,
            'sole_candidate_entries':singles,'winners':sum(r[7]>0 for r in rows),'stops':sum(r[4]=='stop' for r in rows),
            'max_drawdown':dd(rows),'hundredth_close':stamp(rows[99][3]) if len(rows)>=100 else None,
            'hundredth_elapsed_hours':(rows[99][3]-BEGIN)//3600 if len(rows)>=100 else None,
            'single_best':{'symbol':maxrow[1],'entry_utc':stamp(maxrow[2]),'net':maxrow[7]},
            'without_best':net-maxrow[7],'audit':audit,'month':attribution(rows,lambda r:stamp(r[3])[:7],[advance(OPEN,i).strftime('%Y-%m') for i in range(24)]),
            'asset':attribution(rows,lambda r:r[1],symbols),
            'rolling_daily':rolling_stats(rolling_days),'rolling_aligned':rolling_stats(aligned),
            'ledger_sha256':hashlib.sha256((json.dumps(rows,separators=(',',':'))+'\n').encode()).hexdigest()}

def crosscheck(tape,baseline):
    # Read the sealed Round 1 code *only* for a separate comparison.
    sys.path.insert(0,str(LAB/'engine'))
    import sim
    meta=json.loads((LAB/'protocol.json').read_bytes())['data']['sources']['majors']
    original=sim.Tape('majors',meta['json'])
    assert sim.HOLD[9]==96
    try:
        total=0
        for mode in ('all','omit_ZEC'):
            choices=[]
            with (LAB/'inputs/majors.jsonl').open('r',encoding='ascii') as data:
                for line in data:
                    i,_,values=json.loads(line)
                    if mode=='omit_ZEC':
                        values[original.syms.index('ZECUSDT')]=None
                    choices.append((i,sim.pick(10,values,original.syms,None)))
            for cost in sim.CASES:
                out=sim.part(original,'majors',10,choices,'2024-08','2026-08','continuous',cost)
                rows,stats=baseline[mode,cost[0]]
                assert out['trades']==rows and out['audit']==stats['audit']
                assert [out[k] for k in ['net','without_best','draw','n']]==[stats['net'],stats['without_best'],stats['max_drawdown']['absolute'],stats['closed_positions']]
                assert out['hold_sol']==pnl(620000,tape.at('SOLUSDT',tape.limit-1)/tape.at('SOLUSDT',1),cost[0])
                total+=1
    finally:
        original.close()
    return total

def controls(tape,omit,observed):
    trials=[]
    for seed in range(256):
        rows,_,singles=simulate(tape,omit,seed=seed)
        trials.append([seed,len(rows),singles,sum(t[7] for t in rows),dd(rows)['absolute']])
    nets=sorted(v[3] for v in trials)
    return {'count':len(nets),'minimum':min(nets),'p05':nets[ceil(.05*len(nets))-1],'median':median(nets),
            'p95':nets[ceil(.95*len(nets))-1],'maximum':max(nets),
            'at_least_observed':sum(n>=observed for n in nets),'positive':sum(n>0 for n in nets)},trials

def main():
    tape=Tape()
    report={'seal':PIN,'as_of_utc':datetime.now(UTC).isoformat(),'interval':[stamp(BEGIN),stamp(LAST)],
            'units':'Integer microdollars except ratios, event counts and hours. UTC end exclusive. Control median may be half a microdollar.',
            'scope':'Previously inspected history. Distinct positions and disjoint information intervals are not statistical independence.',
            'cadence':cadence(),'reference':{},'rules':{},'controls':{},'sensitivities':{}}
    ratio=tape.at('SOLUSDT',tape.limit-1)/tape.at('SOLUSDT',1)
    for term in TERMS:
        hold=pnl(620000,ratio,term)
        report['reference'][term]={'SOL_position':620000,'SOL_entry_utc':stamp(BEGIN+3600),'SOL_exit_utc':stamp(LAST-3600),
            'SOL_open':tape.at('SOLUSDT',1),'SOL_close':tape.at('SOLUSDT',tape.limit-1),'SOL_net':hold,'SOL_end':CASH+hold,
            'SOL_max_settled_draw':max(0,-hold),'cash_net':0,'cash_end':CASH,'cash_max_draw':0}
    ledgers=[]
    baseline={}
    rolling_export=[]
    placebo=[]
    for mode in ('all','omit_ZEC'):
        omit=mode!='all'
        syms=[s for s in tape.symbols if not omit or s!='ZECUSDT']
        report['rules'][mode]={}
        report['sensitivities'][mode]={}
        for term in TERMS:
            rows,audit,singles=simulate(tape,omit,term)
            stats=profile(rows,audit,singles,syms)
            stats['excess_over_SOL']=stats['net']-report['reference'][term]['SOL_net']
            report['rules'][mode][term]=stats
            ledgers.extend([[mode,term]+row for row in rows])
            rolling_export.extend([[mode,term,*r] for r in rolling(rows)])
            baseline[mode,term]=(rows,stats)
        for variant,kw in [('delay_2h',{'delay':2}),('stop_fill_1pct_worse',{'stop_adjustment':.99}),('stops_disabled_cadence_only',{'stops':False})]:
            rows,audit,singles=simulate(tape,omit,**kw)
            report['sensitivities'][mode][variant]=profile(rows,audit,singles,syms)
            ledgers.extend([[mode,variant]+row for row in rows])
        ctrl,draws=controls(tape,omit,report['rules'][mode]['standard']['net'])
        report['controls'][mode]=ctrl
        placebo.extend([[mode,*trial] for trial in draws])
    report['identical_original_engine_accounts']=crosscheck(tape,baseline)
    csvout(D/'ledgers.csv',['universe','scenario','decision','symbol','entry','exit','reason','principal','price_ratio','pnl','cash'],ledgers)
    csvout(D/'rolling.csv',['universe','scenario','start','end_exclusive','closes','pnl'],rolling_export)
    csvout(D/'controls.csv',['universe','seed','closes','single_candidate','pnl','max_draw'],placebo)
    report['digests']={k:sha(D/k) for k in ['protocol.json','seal.py','score.py','ledgers.csv','rolling.csv','controls.csv']}
    write_json(D/'results.json',report)
    for universe,ns in report['rules'].items():
        print(universe)
        for term,stats in ns.items():
            print(term,[(k,stats[k]) for k in ('net','closed_positions','nonoverlap_history_through_exit','without_best','hundredth_close','sole_candidate_entries','stops')])
        s=ns['standard']
        print('Drawdown',s['max_drawdown'])
        for f in ['month','asset']: print(f,{k:v for k,v in s[f].items() if k!='all'})
        print('Rolling',s['rolling_daily'],s['rolling_aligned'])
        print('Sensitivities',[(k,v['net'],v['closed_positions'],v['hundredth_close']) for k,v in report['sensitivities'][universe].items()])
        print('Control',report['controls'][universe])
    print('SOL:',report['reference'])
    print('Cadence',report['cadence'])
    print('Matching accounts',report['identical_original_engine_accounts'],'receipt',sha(D/'results.json'))
if __name__=='__main__':
    main()

