"""Independent artifact-level accounting and comparison, separate from sealed account engine."""
import csv,sys,json,hashlib
from pathlib import Path
from decimal import Decimal as N,getcontext
from collections import defaultdict,Counter
from datetime import datetime,UTC
getcontext().prec=55
base=Path(__file__).resolve().parent
root=base/'ledger'
starts=N(40000)
safety=N('.01')
checks=Counter()
def prove(b,reason):
    if not b: raise ValueError(reason)
    checks[reason]+=1
def stamp(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def doc(path):
    return json.loads(path.read_text('utf8'))
def rows(file):
    with file.open('r',newline='',encoding='utf8') as f:
        return list(csv.DictReader(f))
def bycase(file):
    out=defaultdict(list)
    for r in rows(root/file): out[r['case']].append(r)
    return out
def validate(folder,filename):
    for part,sha in doc(folder/filename)['sha256'].items():
        prove(stamp(folder/part)==sha,'immutable digest')
def date(epoch):
    return datetime.fromtimestamp(int(epoch),UTC).strftime('%Y-%m')
def same(a,b):
    if a==b: return type(a) is type(b) or (not isinstance(a,bool) and not isinstance(b,bool))
    if None in (a,b) or isinstance(a,bool) or isinstance(b,bool): return False
    try: return N(str(a))==N(str(b))
    except ArithmeticError: return False
def compare(a,b,label):
    if isinstance(a,dict):
        prove(a.keys()==b.keys(),'identical dictionary keys')
        for k,v in a.items(): compare(v,b[k],label+'/'+k)
    elif isinstance(a,list):
        prove(len(a)==len(b),'identical table dimensions')
        for i,v in enumerate(a): compare(v,b[i],label+'/'+str(i))
    else:
        if not same(a,b): raise AssertionError((label,a,b))
        checks['exact common values']+=1
def save(rows,path):
    with path.open('x',encoding='utf8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
def main(out):
    for f in ['Transport.json','Freeze.json','Source.json','ReviewSeal.json']: validate(base,f)
    validate(root,'Receipt.json')
    validate(base/'independent','Transport.json')
    spec={a['baseCurrency']:a for a in doc(base.parent/'spot_fit_213/kucoin_rules.json')['items']}
    turnover={s:{int(r['epoch']):N(r['turnover']) for r in rows(base.parent.parent/'venue_public'/(s+'.csv'))} for s in spec}
    leads=doc(root/'Results.json')
    replicas=doc(base/'independent/Results.json')
    fields=['sales','months','settled_dd','marked_dd']
    prove(leads.keys()==replicas.keys() and len(leads)==12,'all accounts')
    windows=[]
    same_trades=0
    qualified_passive=0
    blocked_passive=0
    review={}
    compare_passive=[]
    sales=bycase('SalesUSD.csv')
    scans=bycase('AdmissionUSD.csv')
    months=bycase('MonthlyUSD.csv')
    for case,detail in leads.items():
        slots,bp,mode=case.split('/')
        qa=replicas[case]
        for key in fields: compare(detail[key],qa[key],case+'/'+key)
        if mode=='retain': compare(detail['no_best'],qa['no_best'],case+'/no_best')
        for x,y in zip(detail['passive'],qa['passive'],strict=True):
            if x[1] is not None and (y is None or y[1] is None):
                blocked_passive+=1
                row=next(z for z in rows(root/'PassiveUSD.csv') if z['slots']==slots and z['bp']==bp and z['endpoint']==datetime.fromtimestamp(x[0],UTC).strftime('%Y-%m-%dT%HZ'))
                prove(row['qualified']=='False' and (row['close_gate'] or row['open_gate'] or row['over']=='True'),'blocked passive retained only as diagnostic')
                compare_passive.append({'case':case,'endpoint':x[0],'note':'one reader withheld a blocked passive figure'})
            else:
                compare(x,y,case+'/passive')
                qualified_passive+=1
        accepted={int(x['D']):x for x in scans[case] if x['status']=='accepted'}
        prove(len(accepted)==len(sales[case])==len(detail['sales']),'one sale per purchase')
        prove(len(scans[case])==2056,'complete review grid')
        all_symbols=set()
        buys=defaultdict(list)
        sold=defaultdict(list)
        for r in sales[case]:
            d,e,x=map(int,(r['D'],r['E'],r['exit']))
            sym=r['symbol']
            pin=spec[sym]
            scan=accepted[d]
            prove(e-d==3600 and d%21600==0 and e<=x<=e+86400,'one-hour lag and 24-hour horizon')
            prove((r['reason']=='time')==(x==e+86400),'exit timing')
            q,p,z=map(N,(r['quantity'],r['buy'],r['sell']))
            prove(q%N(pin['baseIncrement'])==0 and N(pin['baseMinSize'])<=q<=N(pin['baseMaxSize']),'quantity bounds')
            prove(p%N(pin['priceIncrement'])==z%N(pin['priceIncrement'])==0,'ticks')
            for price in [p,z]:
                prove(max(N(pin['minFunds']),N(pin['quoteMinSize']))<=q*price<=N(pin['quoteMaxSize']),'gross bounds')
            debit,credit,net=map(N,(r['debit'],r['credit'],r['net']))
            prove(debit==p*q*N('1.001') and credit==z*q*N('.999') and net==credit-debit,'cash legs')
            prove(debit<=N(r['budget'])<(q+N(pin['baseIncrement']))*p*N('1.001'),'maximal affordable lot')
            prove(N(scan['D_gross'])*100<=turnover[sym][d-3600] and p*q*100<=turnover[sym][e-3600],'both prior turnover tests')
            prove((q*z*100>turnover[sym][x-3600])==(r['over']=='True'),'sale flag')
            prove(net==N(r['move'])-N(r['fees'])-N(r['adjustment'])-N(r['rounding']),'cost decomposition')
            buys[date(e)].append((e,0,sym,debit))
            sold[date(x)].append((x,1,sym,credit))
            all_symbols.add(sym)
            same_trades+=1
        balance=starts
        held={}
        results=[]
        for m in months[case]:
            name=m['month']
            initial=balance+sum(held.values())
            for t,is_sale,sym,value in sorted(buys[name]+sold[name]):
                if is_sale:
                    prove(sym in held,'same-lot inventory')
                    del held[sym]
                    balance+=value
                else:
                    prove(sym not in held and len(held)<int(slots),'no stacked holdings')
                    held[sym]=value
                    balance-=value
                    prove(balance>=0,'cash funded')
            settled=balance+sum(held.values())
            net=settled-initial
            prove(net==N(m['net']),'monthly cash proof')
            payout=max(N(0),min(N(4000),balance,settled-starts)) if mode=='pay' and name!='2026-12' else N(0)
            payout=payout-payout%safety
            prove(N(m['paid'])==payout,'payout cannot use principal')
            balance-=payout
            prove(balance==N(m['cash']) and balance+sum(held.values())==N(m['settled']),'cash and holdings')
            prove(len(held)==int(m['open_count']),'open count')
            if name!='2026-12': results.append((name,initial,net,settled))
        prove(not held and len(results)==16,'complete months and flat terminal')
        review[case]={'sales':len(sales[case]),'markets':len(all_symbols),'full_months':len(results)}
        if mode=='retain':
            for i in range(5):
                rolling=sum(x[2] for x in results[i:i+12])
                prove(rolling==results[i+11][3]-results[i][1],'12-month rolling reconciliation')
                windows.append({'case':case,'start':results[i][0],'through':results[i+11][0],'opening':results[i][1],'ending':results[i+11][3],'gain':rolling,'monthly_average':rolling/12,'difference_to_48000':rolling-48000})
    out.mkdir(exist_ok=False)
    save(windows,out/'RollingUSD.csv')
    data=dict(utc=datetime.now(UTC).isoformat(),cases=review,total_sale_rows=same_trades,checks=checks,total_checks=sum(checks.values()),
              matches=qualified_passive,blocked_diagnostics=blocked_passive,passive_differences=compare_passive,
              verified={'ledger/Results.json':stamp(root/'Results.json'),'independent/Results.json':stamp(base/'independent/Results.json'),'RollingUSD.csv':stamp(out/'RollingUSD.csv')})
    (out/'Agreement.json').write_text(json.dumps(data,indent=2)+'\n',encoding='ascii')
    print('Verified',sum(checks.values()),'checks across',same_trades,'sale rows and',len(windows),'overlapping windows')
if __name__=='__main__':
    main(base/(sys.argv[1] if len(sys.argv)>1 else 'review'))
