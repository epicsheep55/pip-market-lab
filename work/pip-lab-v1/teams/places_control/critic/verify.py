"""Post-run reconciliation of frozen evidence, ledger fields and period sums."""
from collections import Counter
from decimal import Decimal
from datetime import datetime, UTC, date
import json
from replay import SOURCE, HERE, RATES, PERIODS, SYMS, PHASE, records, sha, check


def load(name):
    return json.loads((HERE/name).read_text(encoding='utf-8'))


def go():
    audit, clock = load('Check.json'), load('Clock.json')
    hashes = 0
    for root, checks in [(HERE,load('Freeze.json')['sha256']), (HERE,load('ClockFreeze.json')['sha256']),
                         (SOURCE,audit['sources']), (HERE,audit['local']), (HERE,clock['local'])]:
        for path, digest in checks.items():
            check(sha(root/path)==digest, f'File changed {path}')
            hashes+=1
    evidence = list(records(HERE/'Results.csv'))
    limits = list(records(HERE/'Clock.csv'))
    ledger = [r for r in records(SOURCE/'Sales.csv') if r['mode']=='Keep' and not r['excluded']]
    prices = {s:{v['date']:[int(Decimal(v[k])*100_000_000) for k in ['open','close']]
                 for v in records(SOURCE/'prices'/f'{s}.csv')} for s in SYMS}
    common,report={},[]
    comparisons=fields=0
    for w,(first,last) in PERIODS.items():
        keys={}
        for c in RATES:
            rows=[r for r in ledger if r['window']==w and r['cost']==c]
            facts=next(t for t in audit['facts'] if (t['cost'],t['window'])==(c,w))
            keys[c]={(r['entry'],r['ticker'],r['exit'],r['reason']) for r in rows}
            events=[]
            for row in rows:
                events.append((row['entry'],2,row['ticker'],row))
                events.append((row['exit'],PHASE[row['reason']],row['ticker'],row))
            cash=settled=8_000_000
            seq=0
            fixed,ratio={'standard':(6_200,998),'stress':(12_400,995)}[c]
            for d,phase,ticker,row in sorted(events,key=lambda ev:ev[:3]):
                if phase==2:
                    cash-=620000+fixed
                    continue
                seq+=1
                price,denom=prices[ticker][d][int(phase==4)],prices[ticker][row['entry']][0]
                if phase==3:
                    price,denom=85,100
                credit=620000*price*ratio**2//(denom*1000000)
                gross=620000*price//denom-620000
                net=credit-620000-fixed
                cash+=credit
                settled+=net
                elapsed=(date.fromisoformat(d)-date.fromisoformat(row['entry'])).days
                expected=dict(sequence=seq,stake=620000,credit=credit,gross=gross,net=net,fixed=fixed,
                              costs=gross-net,cash=cash,realized=settled,elapsed=elapsed)
                for field,n in expected.items():
                    check(int(row[field])==n, f'Discrepancy in {field} at {w} {c} {seq}')
                    fields+=1
            check(seq==facts['lots'] and cash==settled==facts['final_cash'],'Settlement')
            windows=[t for t in evidence if t['window']==w and t['cost']==c]
            for k in range(1,12):
                segment=[t for t in windows if int(t['shift'])==k]
                check(Counter(t['year'] for t in segment)==Counter(['all']+[str(y) for y in range(first.year,last.year+1)]),
                      'Missing shift or year')
                total=next(t for t in segment if t['year']=='all')
                for field in ('lots','net','original','early_dates','earlier_years','nights','original_nights',
                              'gap_fills','low_fills','stop_to_close','stop_to_stop_same_day',
                              'omit_stop_original','omit_stop_shifted'):
                    check(sum(int(t[field]) for t in segment if t['year']!='all')==int(total[field]),'Annual mismatch')
                    comparisons+=1
                base=next(t for t in limits if t['window']==w and t['cost']==c and int(t['shift'])==k)
                check(int(base['lead_floor'])<=int(base['lead_base'])<=int(base['lead_ceiling']),'Bounds')
                check(int(total['original'])-int(total['net'])==int(base['lead_base']),'Shift mismatch')
            report.append(dict(window=w,cost=c,lots=seq,settled=settled,last_sale=rows[-1]['exit'],
                               entry_threshold=10*(620000+fixed), room=settled-10*(620000+fixed)))
        common[w]=dict(shared_lots=len(keys['standard']&keys['stress']),
                       shared_start_dates=len({t[0] for t in keys['standard']}&{t[0] for t in keys['stress']}))
    result=dict(utc=datetime.now(UTC).isoformat(), checksums=hashes, matched_sale_fields=fields,
                annual_sum_checks=comparisons, matched_clock_rows=len(limits),
                paired_lots=11*len(ledger), shared_cost_exposures=common, settlement=report,
                code=sha(HERE/'verify.py'))
    (HERE/'Verified.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2))


if __name__=='__main__':
    go()
