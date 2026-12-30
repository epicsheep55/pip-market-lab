"""Verify the saved dual-signal comparison, monthly totals and excluded purchases."""
from decimal import Decimal as D
from pathlib import Path
import re
import sys
import runpy

HERE=Path(__file__).resolve().parent
modules=runpy.run_path(str(HERE/'compare.py'))
check=modules['check']
read,sha,key,pack,save,grouped,SOURCE=[check[x] for x in ('read','sha','key','pack','save','grouped','SOURCE')]


def cases(path):
    table=read(HERE/path)
    record={key(x):x for x in table}
    assert set(record)==set(check['CASES']) and len(table)==8
    return record


def confirm_months(case,old,new,monthly,total):
    rows=[r for r in monthly if key(r)==case]
    assert len(rows)==len({r['month'] for r in rows})==(16 if case[0]=='full' else 4)
    for label,data in [('old',old),('dual',new)]:
        sales=data[case].values()
        funds=D(8)
        for row in rows:
            month=row['month']
            exited=[x for x in sales if x['exit'][:7]==month]
            purchases=[x for x in sales if x['entry'][:7]==month]
            net=sum(D(x['net']) for x in exited)
            funds+=sum(D(x['credit']) for x in exited)-sum(D(x['debit']) for x in purchases)
            carry=sum(D(x['debit']) for x in sales if x['entry'][:7]<=month<x['exit'][:7])
            assert len(exited)==int(row[label+'_sales'])
            assert net==D(row[label+'_net']) and funds==D(row[label+'_cash_end'])
            assert carry==D(row[label+'_open_debit_end'])
        assert funds==D(total[label+'_cash'])
        assert sum(D(x[label+'_net'])>0 for x in rows)==int(total[label+'_positive'])
    if case[0]=='restart':
        for record in rows:
            peer,=[x for x in monthly if key(x)==('full',*case[1:]) and x['month']==record['month']]
            for label in ('old','dual'):
                for col in ('sales','debits','credits','net'):
                    assert D(peer[label+'_'+col])==D(record[label+'_'+col])


def verify(create):
    info=check['reconcile'](False)
    modules['compare'](False)
    source=grouped(SOURCE,'Sales')
    payments=grouped(HERE,'Sales')
    summary,totals,effects=map(cases,['Summary.csv','expansion/Totals.csv','residual/Attribution.csv'])
    months=read(HERE/'expansion/Monthly.csv')
    changes=read(HERE/'residual/Changes.csv')
    assert len(months)==80 and len(changes)==142
    doc=(HERE/'Review.md').read_text(encoding='utf-8').replace('−','-')
    for case,row in summary.items():
        window,feed,fee=case
        confirm_months(case,source,payments,months,totals[case])
        assert D(totals[case]['dual_minus_old_net'])==D(row['delta'])
        assert D(totals[case]['dual_positive'])==(9 if window=='full' else 0)
        ledger,evidence=source[case],payments[case]
        diff=[x for x in changes if key(x)==case]
        assert {x['decision'] for x in diff}==ledger.keys() ^ evidence.keys()
        for x in diff:
            d=x['decision']
            assert D(x['net_change'])==D(evidence.get(d,{'net':0})['net'])-D(ledger.get(d,{'net':0})['net'])
        for group in ('single','conflict','displaced','added'):
            part=[D(x['net_change']) for x in diff if x['group']==group]
            assert sum(part)==D(effects[case][group+'_effect'])
        direct=sum(D(x['net_change']) for x in diff if x['group'] in ('single','conflict'))
        assert direct==D(effects[case]['direct_effect'])
        assert D(row['delta'])==direct+D(effects[case]['timing_effect'])==D(effects[case]['total_effect'])
        values=[window.title(),{'kucoin':'KuCoin','binance':'Binance'}[feed],'Base' if fee=='0' else 'Extra',
                row['sales'],f"{D(row['daily']):.4f}",f"{D(row['cash']):.4f}",f"{D(row['delta']):+.4f}"]
        assert '| '+' | '.join(values)+' |' in doc, values
    for path in HERE.rglob('*.md'):
        for ref in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf-8')):
            target=path.parent/ref
            if ref.endswith('/'):
                assert target.is_dir(), (path,ref)
            elif ref!='Release.json':
                assert target.is_file(), (path,ref)
    files={f.relative_to(HERE).as_posix():sha(f) for f in sorted(HERE.rglob('*'))
           if f.is_file() and f.name!='Release.json' and f.suffix in {'.md','.json','.py','.csv','.txt'}}
    result=dict(historical=True,passed=info['passed'],cases=8,new_quote_pairs=0,
                key=['window','feed','micro'],completed_month_pairs=len(months),changed_trades=len(changes),
                original_days=487,restart_days=122,overlapping=True,
                previously_priced_sales=info['verified']['Sales'],proven_joint_receipts=0,
                owners=['ideas','steady','dip','breadth','recovery','retest','critic','expansion',
                        'residual','downside'],files=files)
    print('Release.json',save('Release.json',pack(result),create))


if __name__=='__main__':
    if not __debug__ or sys.version_info[:2]!=(3,12) or sys.argv[1:] not in ([], ['create']):
        raise SystemExit('Use Python 3.12 -B -I -S')
    verify(bool(sys.argv[1:]))
