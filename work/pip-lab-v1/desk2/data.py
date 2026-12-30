"""A static comparison built entirely from the frozen simulation files. No app or wallet."""
from pathlib import Path
import sys,os,json,hashlib,zipfile,base64,csv,io,re,collections,tempfile,time
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
RUN=LAB/'round2b'
OUT=LAB.parents[1]/'outputs'/'Pip-Choices'
WEB=LAB.parent/'pip-marks/dashboard/web'
sys.path.insert(0,str(RUN))
import run as pr
from logic import canon,ok,sha,get,iso,ts,SPLITS,SEED,m,MODES
PIN='5ac58f8d8a5793cc24c6da6b0f23cd46cc1b58baeb8fdec22023326dd43d5f64'
RECEIPT='2f459559d223160fb032e570ec0f88504eedacbbd75fe37c2fa810aac9a02e4f'
RESULTS='89168bb1708e7a740466549d516cd4a7bf8564c473561088bb78005616ed0c95'
RAW=RUN/'r01'
def clips():
    pr.locked(PIN)
    q=get(RAW/'receipt.json')
    ok(sha(q)==RECEIPT)
    record=json.loads(q)
    pre=get(RAW/'results.json')
    ok(sha(pre)==RESULTS==record['output'])
    v=json.loads(pre)
    ok(v['protocol']==PIN and record['protocol']==PIN and pr.measure(record['workers'])==(12,record['common_ns']))
    b=pr.read_books(RAW,PIN,record['workers'])
    ok(canon(pr.result(RAW,PIN,record['workers']))==pre)
    prior=LAB/'round2/r01'
    matches={}
    for f in sorted(prior.glob('arm-*.json')):
        a=json.loads(get(f));n=json.loads(get(RAW/f.name))
        ok(a.pop('policy')==sha(get(prior.parent/'Protocol.json')) and n.pop('policy')==PIN)
        ok(a==n)
        matches[f.name]=sha(canon(a))
    ok(len(matches)==11 and not (prior/'results.json').exists())
    info=dict(failed_original='worker identity did not match wrapper',corrected=PIN,
              rehearsal_results_matched=matches,receipt=RECEIPT,output=RESULTS,actual_processes=record['overlap'],
              common_ns=record['common_ns'],started=iso(record['started']//10**9),ended=iso(record['ended']//10**9))
    return v,b,info
def file_csv(header,rows):
    fn=io.StringIO()
    w=csv.writer(fn,lineterminator='\n')
    w.writerow(header)
    for r in rows:
        ok(len(header)==len(r))
        w.writerow(r)
    return fn.getvalue().encode('utf8')
def usd(n):
    if n is None:return ''
    ok(type(n)is int)
    n1,n2=divmod(abs(n),1_000_000)
    return ('-'if n<0 else '')+f'{n1}.{n2:06}'
def trades(group,row,meta):
    seen=0
    for t in row['trades']:
        d,s,b,e,why,arm,size,pnl,balance,held,cost=t
        seen+=pnl
        ok(SEED+seen==balance and held>=0)
        yield [*meta,iso(d),s,iso(b),iso(e),why,arm,*map(usd,[size,pnl,balance,held,cost])]
    ok(row['closed_net']==seen)
def exports(data,books,info):
    choices=[];practice=[];accounts=[];sales=[];profiles=[];months=[]
    prefix=['basket','policy','cost_case','split']
    for group,basket in data['outcome'].items():
        for i,p in books[group].items():
            for entry in p['history']:
                for tag,c in entry['values'].items():
                    practice.append([group,i,entry['start'],tag,c['n'],usd(c['net']),usd(c['hold_sol']),usd(c['best']),c['hash']])
        for q in basket['months']:
            for i,v in q['rank'].items():
                choices.append([group,q['asof'],q['earliest'],i,v['n'],v['winning'],*map(usd,[v['net'],v['stress'],v['sol'],v['omitted'],v['latest']]),
                               q['blocked']==int(i),','.join(k for k,n in q['decision'].items()if n==int(i))])
            for k,a in q['decision'].items():
                profiles.append([group,q['asof'],q['earliest'],k,a,q['blocked']if k=='retire'else None])
        for trial in basket['portfolios']:
            z=trial
            meta=[group,z['policy'],z['scenario'],z['division']]
            recorded=z['net']is not None
            missing=z['first_gap']
            ok(recorded==(missing is None))
            accounts.append([*meta,'complete'if recorded else 'unpriced',z['closes'],z['month_count'],z['skip'],
               usd(z['net']),usd(z['net']+SEED if recorded else None),usd(z['closed_net']),usd(z['cost']),usd(z['locked']),
               usd(z['draw']),usd(z['settled_high']),usd(z['without_trade']),usd(z['without_month']),usd(basket['sol'][z['scenario']]),
               missing['symbol']if missing else '',iso(missing['unknown'])if missing else ''])
            sales.extend(trades(group,z,meta))
            for mo in z['reports']:
                months.append([*meta,mo['month'],mo['arm'],mo['closes'],usd(mo['net']),usd(mo['settled'])if mo['net']is not None else None,
                  usd(mo['held']),*[mo['audit'].get(k,0)for k in ('signals','overlap','month_end','too_small','time','stop','no_entry','unpriced','cash_month')]])
    ok(len(practice)==1764 and len(accounts)==225 and len(choices)==420 and len(profiles)==263 and len(sales)==9405)
    return {'Process.json':(json.dumps(info,sort_keys=True,indent=2)+'\n').encode(),
       'Rehearsals.csv':file_csv(['basket','arm','month','cost_case','closes','net_usd','sol_usd','best_gain_or_zero_usd','ledger_hash'],practice),
       'Trailing.csv':file_csv(['basket','decision_month','first_input_month','rule','sales','positive_months','net_usd','stress_usd','sol_usd','omit_best_usd','prior_month_usd','retired_for_one_month','chosen_in'],choices),
       'Choices.csv':file_csv(['basket','decision_month','first_input_month','policy','planned_rule','retirement'],profiles),
       'Accounts.csv':file_csv([*prefix,'status','closed_sales','completed_months','cash_months','net_usd','final_usd','closed_net_usd','costs_on_closed_usd','protected_on_settlement_usd','settled_drawdown_usd','settled_high_usd','omit_best_trade_usd','omit_best_month_usd','passive_sol_usd','missing_symbol','first_missing_utc'],accounts),
       'Months.csv':file_csv([*prefix,'month','rule','closes','net_usd','settled_usd','protected_on_settlement_usd','signals','overlap','month_end','too_small','time','stop','no_entry','unpriced','chose_cash'],months),
       'Sales.csv':file_csv([*prefix,'decision_utc','symbol','entry_utc','exit_hour_utc','exit','rule','stake_usd','net_usd','after_sale_usd','protected_usd','cost_usd'],sales)}
