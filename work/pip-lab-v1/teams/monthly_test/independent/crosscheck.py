"""Compare locked independent output with the lead's published ledgers."""
from pathlib import Path
from decimal import Decimal as D
import json, sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
import review as r

def read(file):
    return json.loads(file.read_text(encoding='utf8'))

def main():
    r.receipt('local',False)
    r.receipt('conditional',False)
    run, here = r.RUN,r.HERE
    local=read(here/'Local.json')
    summary=read(run/'Summary.json')
    rebuilt=read(here/'Reconstruction.json')
    dated=r.rows(run/'Dated.csv')
    assert len(dated)==24
    checks={(c,m['day']):m for c in r.RATES for m in local[c]['months']}
    errors=[]
    for m in dated:
        assert m['year']=='2024'
        independent=checks.pop((m['cost'],m['day']))
        for k in ('net','gain'):
            diff=abs(D(m[k])-D(independent[k]))
            assert diff<=r.CENT_TOL
            errors.append(diff)
    assert not checks
    for c in r.RATES:
        s=summary['dated']['2024/'+c]
        loc=local[c]
        assert all(loc[k]==s[k] for k in ('worst','worst_day','end','losses','trough'))
        assert loc['at_least_4000']==s['hits']
        assert abs(D(loc['drawdown_pct'])-D(s['drawdown_pct']))<=D('.005')
    for key,b in rebuilt.items():
        s=summary[key]
        for left,right in [('end','end'), ('saving','saved_2020'), ('cash','spendable_before_final_settlement'),
                ('sales_due','final_pending_sales'),('unpaid_dividends','final_claims'),('fees','fees'),
                ('trading_gain_2021_25','gains_while_spending'),('first_miss','first_miss'),('paid_bills','bills')]:
            assert b[left]==s[right],(key,left,b[left],s[right])
        assert s['total_paid']==4000*b['paid_bills']
        assert s['closures']+s['partial_sales']==b['sale_tickets']
        if key.endswith('/keep'):
            assert b['first_12']==s['first_12']['end'] and b['month_16']==s['first_16']['end']
            assert b['subsequent_hits']==s['subsequent_108']['hits']
            assert b['subsequent_losses']==s['subsequent_108']['losses']
            for left,right in [('full','full'),('first_year','first_12')]:
                l,h=b[left],s[right]
                assert all(l[k]==h[k] for k in ('worst','worst_day','end','losses','trough'))
                assert l['at_least_4000']==h['hits']
                assert abs(D(l['drawdown_pct'])-D(h['drawdown_pct']))<=D('.005')
    assert len(rebuilt)==12
    identifiers=lambda row:(row['omit'],row['cost'],row['policy'])
    sales=r.rows(run/'Settlement.csv')
    months=r.rows(run/'Months.csv')
    assert read(here/'Match.json')['sha256']==r.fingerprint(run/'Months.csv')
    closed={(identifiers(m),m['day']):m for m in months if int(m['sales'])}
    for trade in sales:
        record=closed.pop((identifiers(trade),trade['sale']))
        assert trade['settlement']==r.settlement(trade['sale'])
        assert trade['tickets']==record['sales'] and trade['proceeds']==record['receivable']
        gross,fee,proceeds=map(D,(trade['gross'],trade['fee'],trade['proceeds']))
        assert abs(gross*r.RATES[trade['cost']]+int(trade['tickets'])-fee)<D('.000001')
        assert abs(gross-fee-proceeds)<D('.000001')
    assert not closed
    hashes={p.name:r.fingerprint(p) for p in [Path(__file__),run/'Dated.csv',run/'Settlement.csv',
        run/'Summary.json',here/'Local.json',here/'Reconstruction.json',here/'Match.json']}
    r.output('DatedMatch.json',dict(sha256=hashes,dated_rows=len(dated),dollar_checks=len(errors),
             max_dollar_delta_vs_rounded_local=max(errors),summary_paths=len(rebuilt),
             sale_events=len(sales),total_sale_tickets=sum(int(x['tickets']) for x in sales)))
    print('Dated rows',len(dated),'matched, plus',len(sales),'settlements and',len(rebuilt),'summary checks')

if __name__ == '__main__':
    main()
