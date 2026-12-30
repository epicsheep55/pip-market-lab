"""Seal first, then execute and retain a no-overwrite independent release."""
import csv
from datetime import datetime,timezone
import io
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parent))
from tape import need,HERE,save,blob,sig,check,INDEX,panel
from journal import ACCOUNT,SALES,MONTHS,build,trials,windows,RATES,FUND,TARGET

STUDY={'Plan.md':'096acb8a9000763480bef3247ea45a694d840d5dfb5bf4e148557e4c008d8a02',
       'Interface.md':'a36c58040dde4efce83457b13d32de3c6ae53fce0dcbed99358a3055fcca65f6'}
ORDER=('tape.py','market_test.py','journal.py','journal_test.py','Design.md','release.py','Coverage.json')
CHECKED={'Accounts.csv':ACCOUNT,'Sales.csv':SALES,'Months.csv':MONTHS,
         'Declines.csv':'period,bp,case,marked_ratio,marked_peak,marked_trough,settled_ratio,settled_peak,settled_trough'.split(','),
         'Rolling.csv':'period,bp,case,month0,month11,starting_settled,starting_marked,sales,realized_net,paid,ending_settled,ending_marked,change_marked_incl_paid,hit_months,paid_months'.split(',')}

def controls():
    for n,s in STUDY.items():
        check(HERE.parent/n,s)
    suite=unittest.defaultTestLoader.loadTestsFromNames(['market_test','journal_test'])
    test=unittest.TextTestRunner().run(suite)
    need(test.wasSuccessful() and test.testsRun==17)
    return dict(author='cycle_review',plan=STUDY,sources=INDEX,files={n:sig(blob(HERE/n)) for n in ORDER},units='1e-6',tests=test.testsRun)

def stamp():
    return datetime.now(timezone.utc).isoformat()

def seal():
    need(not (HERE/'Seal.json').exists())
    need(not any((HERE/n).exists() for n in CHECKED))
    save('Seal.json',dict(at=stamp(),frozen=controls()))

def rolling(ms):
    for j in range(len(ms)-11):
        x=ms[j:j+12]
        opening=FUND if not j else ms[j-1].settled
        mark=FUND if not j else ms[j-1].marked
        net=sum(m.net for m in x)
        paid=sum(m.paid for m in x)
        need(x[-1].settled+paid-opening==net)
        yield (x[0].month,x[-1].month,opening,mark,sum(m.sales for m in x),net,paid,x[-1].settled,x[-1].marked,
               x[-1].marked+paid-mark,sum(m.net>=TARGET for m in x),sum(m.paid==TARGET for m in x))

def compare_drawdown(d):
    return (str(d.ratio),d.peak or '',d.date or '')

def score(pin,redo):
    scope=json.loads(check(HERE/'Seal.json',pin))
    need(scope['frozen']==controls())
    if not redo:
        need(not any((HERE/n).exists() for n in CHECKED))
        save('Start.json',dict(at=stamp(),seal=pin))
    need(json.loads(blob(HERE/'Start.json'))['seal']==pin)
    p=panel()
    jobs=build(p)
    buf={n:io.StringIO(newline='') for n in CHECKED}
    writers={n:csv.writer(b,lineterminator='\n') for n,b in buf.items()}
    count={n:0 for n in CHECKED}
    for k,h in CHECKED.items():
        writers[k].writerow(h)
    def add(k,row):
        n=k+'.csv'
        need(len(row)==len(CHECKED[n]))
        writers[n].writerow(row)
        count[n]+=1
    for scope_name,dates in windows().items():
        for rate in RATES:
            for name,case in trials(p,jobs,rate,dates):
                key=(scope_name,rate,name)
                add('Accounts',key+case.account())
                add('Declines',key+compare_drawdown(case.mark_draw)+compare_drawdown(case.closed_draw))
                for trade in case.rows:
                    add('Sales',key+trade)
                for month in case.months:
                    add('Months',key+month)
                if scope_name=='full':
                    for window in rolling(case.months):
                        add('Rolling',key+window)
    need(count['Accounts.csv']==750 and count['Months.csv']==10300 and count['Rolling.csv']==720)
    need(scope['frozen']==controls())
    receipts={}
    for name,out in buf.items():
        obj=out.getvalue().encode('ascii')
        path=HERE/name
        need(path.parent==HERE and path==path.resolve())
        if not redo:
            with path.open('xb') as f:
                f.write(obj)
        need(blob(path)==obj)
        receipts[name]=sig(obj)
    rec={'seal':pin,'start':sig(blob(HERE/'Start.json')),'rows':count,'digests':receipts}
    if not redo:
        save('Independent.json',dict(at=stamp(),record=rec))
    need(json.loads(blob(HERE/'Independent.json'))['record']==rec)
    print('Independent',sig(blob(HERE/'Independent.json')),count)

if __name__=='__main__':
    need(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site and __debug__)
    if sys.argv[1:]==['seal']:
        seal()
    elif len(sys.argv)==3 and sys.argv[1] in ('score','repeat'):
        score(sys.argv[2],sys.argv[1]=='repeat')
    else:
        raise SystemExit('Expected seal or score or repeat and a seal digest')
