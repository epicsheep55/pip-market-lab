"""Reconcile published two-direction totals, then price independently committed buys."""
import sys, math, json, datetime as dt, collections
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from calendar_buy import checked, decide, digest, fresh, check, save, CUTS, SYMS, ROOT, HERE
CAL='d28f32ec017f20518483a75896dfeed1f4bc88cb75b3c4b893bd87ba262da1b4'
CHARGES={'gross':(0,0),'standard':(20,3100),'stress':(50,6200)}
STAKE=620000
CASH=8000000
def day(t):
    return dt.datetime.fromtimestamp(t,dt.timezone.utc).date().isoformat()

def audit(d):
    d.execute('''CREATE TEMP TABLE prices AS
    SELECT ts,symbol,ret_15m_bp AS r,ret_60m_bp AS h FROM read_parquet(?)''',[str(ROOT/'intraday_outcomes.parquet')])
    n,seen,bad_price,n15,n60=d.execute('''SELECT count(*),count(DISTINCT (ts,symbol)),
    count(*) FILTER (WHERE NOT isfinite(r) OR NOT isfinite(h)),count(*)-count(r),count(*)-count(h) FROM prices''').fetchone()
    check(n==seen and bad_price==0)
    d.execute('CREATE TEMP TABLE book AS SELECT stamp,symbol,z,r,h FROM prices JOIN signals USING(ts,symbol)')
    check(d.execute('SELECT count(*) FROM book').fetchone()[0]==seen==d.execute('SELECT count(*) FROM signals').fetchone()[0])
    rows=[]
    for a,b in zip(CUTS,CUTS[1:]):
        obs,actions,pos,signed,up,down=d.execute('''SELECT count(*),count(*) FILTER(WHERE abs(z)>=0.25),
               count(*) FILTER(WHERE abs(z)>=0.25 AND z*r>0),fsum(sign(z)*r) FILTER(WHERE abs(z)>=0.25),
               count(*) FILTER(WHERE z>=0.25),count(*) FILTER(WHERE z<=-0.25)
               FROM book WHERE stamp>=? AND stamp<? AND r IS NOT NULL AND h IS NOT NULL''',[a,b]).fetchone()
        rows.append(dict(eligible=obs,trigger=actions,correct=pos,total_signed_bp=round(signed,8),longs=up,shorts=down))
        check(up+down==actions)
    triggers=sum(x['trigger']for x in rows)
    known=sum(x['eligible']for x in rows)
    avg=sum(x['total_signed_bp']for x in rows)/triggers
    hit=100*sum(x['correct']for x in rows)/triggers
    check((known,tuple(x['trigger'] for x in rows),round(hit,2),round(avg,3))==(523361,(149125,149424),48.37,-.304))
    return dict(count=n,eligible=known,signal=triggers,hit_pct=hit,mean_bp=avg,missing_15=n15,missing_60=n60,details=rows)

def lookup(d,choices):
    keys=[(x['t'], x['s']) for x in choices]
    check(len(keys)==len(set(t//86400 for t,s in keys)))
    d.execute('CREATE OR REPLACE TEMP TABLE selected (at_time BIGINT PRIMARY KEY, symbol VARCHAR)')
    d.executemany('INSERT INTO selected VALUES(?,?)',keys)
    seen=collections.defaultdict(dict)
    for t,s,r in d.execute('SELECT b.stamp,b.symbol,b.r FROM selected a JOIN book b ON a.at_time=b.stamp ORDER BY 1,2').fetchall():
        check(s not in seen[t] and (r is None or math.isfinite(r)))
        seen[t][s]=r
    check(len(seen)==len(keys) and all(tuple(seen[t])==SYMS for t,_ in keys))
    return [(t,s,seen[t][s],{k:r for k,r in seen[t].items()if k!=s})for t,s in keys]

def move(bp):
    return math.exp(bp/10000)

def net(bp,rate,fee):
    return math.floor(STAKE*((10000-rate)/10000)**2*move(bp))-STAKE-2*fee

def eligible(cash,fee):
    return STAKE+2*fee<=min(820000,cash//10)

def tally(fills):
    complete=all(x['peers_x5'] is not None for x in fills)
    delta=sum(x['net'] for x in fills)
    gross=sum(x['raw'] for x in fills)
    fixed=sum(x['fixed'] for x in fills)
    total5=sum(x['peers_x5'] for x in fills) if complete else None
    by_symbol=collections.Counter()
    for x in fills:by_symbol[x['symbol']]+=x['net']
    biggest_win=max([0]+[x['net']for x in fills])
    best_symbol=min(by_symbol,key=lambda k:(-by_symbol[k],k)) if by_symbol else None
    return dict(sales=len(fills),gross_wins=sum(x['raw']>0 for x in fills),net_wins=sum(x['net']>0 for x in fills),
        gross=gross,fixed=fixed,rate_and_rounding=gross-fixed-delta,net=delta,last_cash=CASH+delta,largest_gain=biggest_win,
        best_removed=delta-biggest_win,by_symbol=dict(by_symbol),highest=best_symbol,
        highest_removed=delta-by_symbol[best_symbol] if by_symbol else delta,
        peer_sum_by_five=total5,peer_delta_by_five=5*delta-total5 if complete else None,
        starts_with_missing_peer=sum(x['peers_x5'] is None for x in fills),down15=sum(x['down15']for x in fills))

def run(rows,kind):
    rate,fee=CHARGES[kind]
    cash=CASH
    fills=[]
    state='reached_end'
    stop=None
    for t,s,r,peers in rows:
        if not eligible(cash,fee):
            state='size_limit'
            stop=day(t)
            break
        if r is None:
            state='unknown'
            stop=day(t)
            break
        paid=net(r,rate,fee)
        raw=net(r,0,0)
        previous=cash
        cash+=paid
        check(cash>=0 and paid<=raw-2*fee)
        comparable=None if None in peers.values() else sum(net(v,rate,fee) for v in peers.values())
        fills.append(dict(t=t,symbol=s,net=paid,raw=raw,fixed=2*fee,before=previous,after=cash,peers_x5=comparable,
             down15=move(r)<=.85))
    summary=tally(fills)
    check(summary['last_cash']==cash)
    n=summary['sales']
    return dict(case=kind,status=state,blocked_on=stop,end_cash=None if state=='unknown' else cash,
          no_exposure_after_limit=len(rows)-n if state=='size_limit' else 0,
          first100=tally(fills[:100]) if n>=100 else None,summary=summary),fills

def score(d):
    calendar=(HERE/'Calendar.json').read_bytes()
    check(digest(calendar)==CAL)
    frozen=json.loads(calendar)
    recomputed=decide(d)
    check(tuple(frozen['stats']['sum_checks'])==recomputed['stats']['sum_checks'])
    check(json.loads(json.dumps(recomputed,allow_nan=False))==frozen)
    source=audit(d)
    summaries=[]
    details=[]
    for p in frozen['periods']:
        rows=lookup(d,p['schedule'])
        missing_selected=[(day(t),s)for t,s,r,_ in rows if r is None]
        missing_others=[(day(t),name)for t,_,_,other in rows for name,v in other.items() if v is None]
        accounts={}
        logs={}
        for kind in CHARGES:
            accounts[kind],logs[kind]=run(rows,kind)
        standard=accounts['standard']
        stress=accounts['stress']
        u=standard['summary']
        tests=dict(coverage=not missing_selected and not missing_others,volume=u['sales']>=100,
          positive=standard['end_cash'] is not None and standard['end_cash']>CASH,
          beats_peers=standard['end_cash'] is not None and u['peer_delta_by_five'] is not None and u['peer_delta_by_five']>0,
          positive_stress=stress['end_cash'] is not None and stress['end_cash']>CASH,
          best_win=standard['end_cash'] is not None and u['best_removed']>0,
          best_asset=standard['end_cash'] is not None and u['highest_removed']>0)
        summaries.append(dict(half=p['half'],missing_scheduled=missing_selected,missing_scheduled_peer=missing_others,
             accounts=accounts,checks=tests,passes=all(tests.values())))
        details.append(logs)
    return dict(calendar=CAL,method=digest(Path(__file__).read_bytes()),units='microdollars',reproduced=source,
          periods=summaries,passed_both=all(x['passes'] for x in summaries)),details

if __name__=='__main__':
    with checked()as d:
        report,details=score(d)
    report['fills']=save('Recorded.json',details)
    print(save('Results.json',report),report['reproduced'])
    for p in report['periods']:
        print(p['half'],p['missing_scheduled'],p['missing_scheduled_peer'])
        for k,x in p['accounts'].items():
            print(k,x['status'],x['blocked_on'],x['end_cash'],x['summary'] if k=='standard' else x['summary']['sales'])
            if k=='standard':print(x['first100'])
