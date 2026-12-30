"""Pip decision brief. Derive the three exhibits from immutable local studies."""
import sys,csv,io,json,statistics
from pathlib import Path
from decimal import Decimal as D
F=Path(__file__).resolve().parent
L=F.parent
sys.path.insert(0,str(L/'explore'))
from package import Report,need,sha
PINS={
    "one_day/Agreement.json": "0b9ee98de26fbc23cb5b00c16b5970195c77f680f0b962d89666b81a866a0f5b",
    "one_day/Accounts.csv": "3820d5d4aa570a430539356c799e54c82ca4bf2da9f2a34a2b24a921897e1d0a",
    "one_day/Months.csv": "6d3aa39ae65bba2a3c3ede9308820faea0d580074fc73c7c6339024d71268e10",
    "teams/actual_funds/Agreement.json": "969b044a884015e944413f2f2dbc483ea2436272027a56d1a509d6ca043c9dbf",
    "teams/actual_funds/Results.json": "9f11d17c000e76508c38a7b1980f553c5063a14bf7ee2d1985406d1ac9f31b08",
    "teams/actual_funds/late_start/Results.json": "948edc534f72752cc7cddff42050c1956434fcec8213e0bffbd3aebc30f87129",
    "teams/work_awarded/Ledger.json": "a9a74941490ff11489f6eb8edd900d9f38fdf922f90167eb6d8459eedc92c1dc",
    "teams/work_awarded/Results.json": "2ea665efd1147052c80870ee1f73f47426b5e37179ee2845c90a19b2e60ac0a0",
    "teams/forecaster_awards/results.json": "17ebf84d532320aa4ddd8dc400a1a9aaca118d180f4157564a1b6b4c6aa73a35",
    "teams/cash_from_startups/Result.json": "e3905e69409cba1b40ef096aed3ce24c21588ebad0720991e892a86df64685ec"
}

def cents(n):
    return int(round(D(str(n))*100))

def bind(p):
    p.read(F/'OperatingGuide.md')
    p.read(F/'Plan.md')
    def obj(k):return p.obj(k,PINS[k])
    def rows(k):return list(csv.DictReader(io.StringIO(p.read(k,PINS[k]).decode('ascii'))))
    check=obj('one_day/Agreement.json')
    need(check['fields']==134898 and check['rank_change']==['2020'],'comparison')
    choices=('screen','dilute','original','qqq','cash')
    hist={k+'_'+f:{'12':[],'16':[],'126':[]} for k in choices for f in ('standard','stress')}
    for r in rows('one_day/Accounts.csv'):
        if r['strategy'] in choices and r['months'] in ('12','16'):
            key=r['strategy']+'_'+r['cost']
            hist[key][r['months']].append(cents(r['cash']))
    for r in rows('one_day/Months.csv'):
        if r['strategy'] in choices:
            key=r['strategy']+'_'+r['cost']
            path=hist[key]['126']
            need(cents(r['opening'])==(path[-1] if path else 4000000),'month open')
            path.append(cents(r['closing']))
    for k,paths in hist.items():
        sealed=check['result'][k]
        for n in ('12','16'):
            z=paths[n]
            need(len(z)==127-int(n) and len(z)==sealed[n]['instances'],'cohorts')
            need([min(z),statistics.median(z),max(z)]==[cents(sealed[n][f])for f in ('low','median','high')],'range')
            need(sum(v>=4000000+400000*int(n)for v in z)==sealed[n]['hits'],'hits')
        t=paths['126']
        need(len(t)==126 and t[-1]==cents(sealed['126']['first']),'full')
        path=sealed['126']
        paths['full']=[path['goal_months'],path['negative_months'],round(path['drawdown']*100,2),path['worst_month'],cents(path['worst'])]
    check=obj('teams/actual_funds/Agreement.json')
    fund=obj('teams/actual_funds/Results.json')['outcomes']
    late=obj('teams/actual_funds/late_start/Results.json')
    need(check['mismatches']==0 and check['independent_comparisons']==564,'fund comparison')
    bills={}
    for c in ('base','stress'):
        for name in ('SPMO','MTUM','IVV'):
            o=fund[c][name]
            a,b=o['spending'],late[c][name]
            need(len(a['funded_by_year'])==5 and sum(a['funded_by_year'])==a['bills']==a['paid']/4000,'five years')
            need(b['before']==o['at120'] and b['paid_through_june']==24000 and b['funded']==12,'late')
            need(abs(b['total']-b['before']-b['change'])<0.02,'late change')
            bills[name+'_'+c]=dict(start=a['start'],series=a['funded_by_year'],total=a['ending'],low=a['low'],depleted_savings=a['depleted_savings'],change=-a['depleted_savings'],
                    delay={k:b[k]for k in ('before','change','total','low','cash_left')},first=o['first'],keep=o['at120'])
    ledger=obj('teams/work_awarded/Ledger.json')
    summaries=obj('teams/work_awarded/Results.json')
    need(len(ledger)==len(summaries)==182,'service grid')
    work={}
    for row,s in zip(ledger,summaries,strict=True):
        need(row['summary']==s and len(row['months'])==16,'ledger')
        # Include the two separate comparisons with no client inquiries or no effort.
        key='_'.join(str(s[k])for k in ('price','requested','test'))
        need(key not in work,'unique case')
        m=row['months'][:12]
        for k,h in [('cash','year_cash'),('hours','year_hours'),('net','year_net'),('receipts','year_receipts'),('costs','year_costs')]:
            need(abs(sum(v[k]for v in m)-s[h])<0.02,'service sum')
        need(abs(s['year_cash']-40*s['year_hours']-s['year_net'])<.02,'time')
        w={k:s[k]for k in ('year_gross','year_cash','year_net','year_costs','year_hours','year_receipts','year_hits','later_each',
           'year_losses','collected','orders','outstanding12','peak_hours','within_time','float16')}
        w['months']=[[v['cash'],v['net']] for v in m]
        work[key]=w
    need(p.obj('teams/work_awarded/independent/Comparison.json')['total']==43583,'service review')
    p.read('teams/work_awarded/outputs/PIP-303/Weekly sales repair.xlsx')
    p.read('teams/work_awarded/SampleChecks.json')
    need(len(work)==182 and work['1250_8_standard']['year_net']==49340 and work['1250_8_one_unpaid']['year_net']==39540,'offer')
    prize=obj('teams/forecaster_awards/results.json')['panels']['first_seasonal_cycle']
    need(cents(prize['best_gross'])==1369100 and cents(prize['best_budget']['base']['monthly_after_time'])==79092,'awards')
    blocked=obj('teams/cash_from_startups/Result.json')['pressure_USD'][-1]
    need(blocked['blocked']==10000 and blocked['gaps_12_16']==[58000,74000],'private')
    return dict(hist=hist,bills=bills,work=work)

if __name__=='__main__':
    Report(F,'Brief',bind).run(sys.argv[1:])
