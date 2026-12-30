"""Separate unconnected research ledgers after the first blocked attempted sale.
Uses the original, unchanged independent simulation and its original thresholds.
"""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from archive import raw,HERE,sha,encode,report,check,load,json,D,date
from fractions import Fraction as Q
from datetime import datetime,timezone
from replay import Book,RANGES,RULES,KEYS,M,limits,pack,FrozenExit
from rank import signals
from perform import pins,trials,stamp
from proof import bounds
from economy import analyze
import synthetic
ORIGINAL='a6c8b5c921780ecb5698703f1780704a757d5df3973024e1cb0a5d4db13209d0'
LEAD='6b97809c866190fbd00d7aaf103c97a13f72fbc940664ff2c58f14b384915937'
BLOCK='c60afdb1f4dd27c1f09fbaa01e43cd9053a6c08282ffa25cd57ee90bbb61713c'
PROTOCOL='7553ec244c1fc1cf8198fc79abac2954e693314d955f9a6ec7673b121a3f64a2'
STATUS='case,state,day,name,reason'
def signed():
    original=raw(HERE/'Seal.json')
    check(sha(original)==ORIGINAL,'original seal drift')
    spec=json.loads(original)
    check(all(spec[k]==v for k,v in pins().items()),'original scripts changed')
    check(sha(raw(HERE/'Blocked.json'))==BLOCK,'original blockage drift')
    check(sha(raw(HERE.parent/'Completion.md'))==PROTOCOL,'recovery protocol drift')
    return dict(original=ORIGINAL,lead=LEAD,halt=BLOCK,supplement=PROTOCOL,
            supplement_reader=sha(raw(HERE/'isolate.py')),support=sha(raw(HERE/'DiagnosticSeal.json')))

def truncate(book,error,daily,weekly,sales):
    key,day,coin,why,gross,previous,limit=error.args
    failed=date.fromisoformat(day)
    check(book.key==key and book.today==failed,'clock')
    check(not book.history or book.history[-1][1]==failed-D,'partial capture')
    daily.extend(book.history)
    weekly.extend(r for r in book.triggers if r[1]<failed)
    sold=[r for r in book.sales if r.sold<failed]
    sales.extend(sold)
    holding=book.holdings[coin]
    basis=book.panel[failed-2*D][coin]
    allowance=Q(basis.volume*basis.low*M,100)
    check(int(allowance)==limit,'cap')
    active=' '.join(sorted(book.holdings))
    minval=book.minimum[coin]
    check(gross+previous > allowance or gross<minval,'not blocked')
    if book.history:
        prior=book.history[-1]
        check(prior[2]+prior[3]+sum(r[5] for r in book.history)==40_000*M+sum(r.pnl for r in sold),'partial book')
    return dict(trigger=list(error.args),last_complete=book.history[-1][1].isoformat() if book.history else None,
        previous_holdings=book.history[-1][-1] if book.history else '',
        at_attempt=active,admission_date=holding.day.isoformat(),debit=holding.budget,
        basis=holding.basis,minimum=int(minval),measured=(failed-2*D).isoformat(),
        prior_low=str(basis.low),prior_volume=str(basis.volume),precise_cap_micro=str(allowance))

def exercise():
    tests=trials()
    a=synthetic.book()
    earlier=a.panel[synthetic.MON]['ADA']
    a.panel[synthetic.MON-D]['ADA']=earlier._replace(volume=Q(1))
    a.panel[synthetic.MON+D]['ADA']=earlier._replace(open=Q(70),low=Q(69))
    d=[];w=[];s=[]
    try:
        a.run()
        raise ValueError('should have stopped')
    except FrozenExit as err:
        z=truncate(a,err,d,w,s)
    check(z['trigger'][2:4]==['ADA','gap'],'missing trigger')
    check(len(d)==1 and len(w)==1 and not s and z['last_complete']=='2024-01-01','wrong truncation')
    b=synthetic.book().run()
    check(len(b.history)==14,'interference')
    return tests

def seal():
    print('supplement',report('IsolatedSeal.json',encode(dict(utc=stamp(),inputs=signed(),tests=exercise()))))

def complete(pin,other):
    spec=signed()
    b=raw(HERE/'IsolatedSeal.json')
    check(sha(b)==pin and json.loads(b)['inputs']==spec and exercise()==20,'change')
    check(len(other)==64 and all(c in '0123456789abcdef' for c in other),'corroborator')
    when=stamp()
    panel=load()
    grid=signals(panel)
    minimum=limits()
    rows={k:[] for k in KEYS}
    statuses=[]
    partial_daily=[]
    partial_weekly=[]
    partial_sales=[]
    halted={}
    finished=[]
    for period in RANGES:
        for charge in (20,50):
            base=None
            for mode in RULES:
                ident=f'{period}/{charge}/{mode}'
                if mode in ('skip','drop') and base is None:
                    statuses.append((ident,'dependent','','',''))
                    continue
                omission=''
                skip=()
                if mode=='drop':omission=base.omissions()[0]
                if mode=='skip':skip=base.omissions()[1]
                book=Book(panel,grid,minimum,ident,omission,skip)
                try:
                    book.run()
                except FrozenExit as e:
                    statuses.append((ident,'blocked',*e.args[1:4]))
                    halted[ident]=truncate(book,e,partial_daily,partial_weekly,partial_sales)
                    continue
                if mode=='liquid':base=book
                statuses.append((ident,'complete','','',''))
                rows['Weekly.csv'].extend(book.triggers)
                rows['Daily.csv'].extend(book.history)
                rows['Sales.csv'].extend(book.sales)
                rows['Summary.csv'].append(book.summary)
                finished.append(book)
    check(len(statuses)==36 and len(set(r[0] for r in statuses))==36,'case matrix')
    check(next(iter(halted.values()))['trigger']==json.loads(raw(HERE/'Blocked.json'))['trigger'],'first stopped attempt')
    out={k:pack(KEYS[k],rows[k]) for k in KEYS}
    metrics,month,attr=analyze(finished)
    overview,witness=bounds(panel)
    out.update({'Status.csv':pack(STATUS,statuses),'Attempts.json':encode(halted),
        'PartialDaily.csv':pack(KEYS['Daily.csv'],partial_daily),
        'PartialWeekly.csv':pack(KEYS['Weekly.csv'],partial_weekly),
        'PartialSales.csv':pack(KEYS['Sales.csv'],partial_sales),
        'Attribution.csv':attr,'Economy.json':encode(metrics),'Monthly.csv':month,
        'Ranking.json':encode(overview),'Ambiguity.csv':witness})
    check(signed()==spec,'method drift')
    files={n:report(n,payload) for n,payload in out.items()}
    rec=dict(since=when,until=stamp(),review=pin,lead=other,outputs=files)
    if (HERE/'Run.json').exists():
        old=json.loads(raw(HERE/'Run.json'))
        check(all(old[k]==rec[k] for k in ('review','lead','outputs')),'different result')
        rec=old
    print('independent run',report('Run.json',encode(rec)))
    print('complete',len(finished),'blocked',len(halted),'dependent',36-len(halted)-len(finished))
    print('diagnostic',overview)
if __name__=='__main__':
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12),'isolated Python 3.12')
    if sys.argv[1:]==['seal']:seal()
    elif len(sys.argv)==4 and sys.argv[1]=='score':complete(*sys.argv[2:])
    else:raise ValueError('seal or score [supplement pin] [other pin]')
