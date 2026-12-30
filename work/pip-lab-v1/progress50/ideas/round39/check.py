"""PIP-365. Read-only comparison of signed terms, per-event averages and released diagnostics."""
from collections import Counter
from fractions import Fraction as Q
from pathlib import Path
import re
import runpy
import sys

HERE=Path(__file__).resolve().parent
v=runpy.run_path(str(HERE/'reconcile.py'))
sha,load,read,pack,save=[v[x] for x in ('sha','load','read','pack','save')]
case_key,CASES,NAMES,display,summary=[v[x] for x in ('case_key','CASES','NAMES','display','summarize')]
mean=v['metrics']['mean']
AGREEMENT='dcc8f6604db197470b5f695e4029b87be5bd11a195aea0c2f15b890cabc0721b'
OWNERS=['ideas','steady','dip','breadth','downside','recovery','retest','critic','expansion','residual']


def index(path,field=None):
    rows=read(HERE/path)
    def identity(r):
        return (*case_key(r),r[field]) if field else case_key(r)
    keyed={identity(x):x for x in rows}
    assert len(rows)==len(keyed)
    return keyed


def review_subset(events,r):
    totals=summary(events)
    for local,other in [('nominations','picks'),('eligible','eligible'),('refused_close','close'),
                        ('refused_open','open'),('missing_pick','missing_pick'),('incomplete','blocked'),
                        ('sole','no_peer'),('no_eligible','none_fit'),('failed_with_peers','refused_with_peers'),
                        ('matched','matched'),('peer_orders','matched_peers'),
                        ('vs_peer_ahead','peer_wins'),('vs_peer_tie','peer_ties'),('vs_peer_behind','peer_losses'),
                        ('vs_cash_ahead','cash_wins'),('vs_cash_tie','cash_ties'),('vs_cash_behind','cash_losses')]:
        assert totals[local]==int(r[other]),(local,other,totals[local],r[other])
    assert not int(r['missing_terms']) and not int(r['unresolved_terms'])
    for local,other in [('pick_net','picked_mean'),('peer_net','peer_mean'),('gap','gap_mean')]:
        assert display(totals[local])==r[other],(local,other,display(totals[local]),r[other])
    if totals['matched']:
        assert totals['gap']==Q(r['gap_mean_exact'])
    else:
        assert not r['gap_mean_exact']
    return totals


def crosscheck(events,totals):
    for name,pin in {
        'residual/Picked.csv':'3edcee51c579db1c612a3cd8ef794498598f748fb943152b51bb0587974567cd',
        'residual/Sensitivity.csv':'b1e6a5284e7b04403b21260391f614b785a61904b294deb74d3be87b91563852',
        'expansion/Eligibility.csv':'597686352f63b6e1e56ace3f72e8ebb93352a9714104b814b6744727760153c7',
        'expansion/Sizes.csv':'598885d0567f280b8b13785a250a00ebf7947d2b08ea539195e126a5c768ddb1',
    }.items():
        assert sha(HERE/name)==pin,name
    picked=index('residual/Picked.csv','picked')
    omitted=index('residual/Sensitivity.csv','subset')
    checks=index('expansion/Eligibility.csv')
    sizes=index('expansion/Sizes.csv','size')
    assert (len(picked),len(omitted),len(checks),len(sizes))==(56,16,8,64)
    for case,values in zip(CASES,totals,strict=True):
        w,f,m=case
        assert case_key(values)==case
        series=[x for x in events if x['feed']==f and x['micro']==m and (w=='full' or x['restart']=='1')]
        a=review_subset(series,omitted[case+('all',)])
        b=review_subset([x for x in series if x['symbol']!='ZEC'],omitted[case+('without_zec_picks',)])
        assert a['gap']==values['gap'] and b['gap']==values['nonzec_gap']
        contributions=Q(0)
        for s in NAMES:
            part=[x for x in series if x['symbol']==s]
            row=picked[case+(s,)]
            subtotal=review_subset(part,row)
            contribution=(subtotal['gap'] or Q(0))*subtotal['matched']/a['matched']
            assert isinstance(contribution,Q)
            assert Q(row['contribution_exact'])==contribution
            contributions+=contribution
        assert contributions==a['gap']
        c=checks[case]
        for local,other in [('nominations','scheduled'),('eligible','selected_ok'),('incomplete','withheld'),
                            ('refused_close','selected_close'),('refused_open','selected_open'),('sole','sole'),
                            ('no_eligible','failed_without_peers'),('failed_with_peers','failed_with_peers'),
                            ('matched','comparable')]:
            assert a[local]==int(c[other])
        failed=[x['peer_net'] for x in series if x['category']=='refused']
        assert mean(failed)==Q(int(c['exact_mean_num']),int(c['exact_mean_den']))
        for i in range(8):
            group=[x for x in series if x['known_ok']==i]
            item=sizes[case+(str(i),)]
            assert len(group)==int(item['dates'])
            assert Counter(x['status'] for x in group)==Counter({s:int(item['selected_'+s]) for s in ('ok','close','open')})


def cents(v):
    return format(Q(v)*100,'.4f')


def lines(rows):
    for r in rows:
        labels=[r['window'].title(),{'kucoin':'KuCoin','binance':'Binance'}[r['feed']],
                'Base' if r['micro']=='0' else 'Extra',str(r['nominations']),str(r['matched']),
                str(r['vs_peer_ahead']),str(r['vs_cash_ahead'])]
        results=[cents(r[n]) for n in ('pick_net','peer_net','gap','median_gap','nonzec_gap')]
        yield '| '+' | '.join(labels+results)+' |'


def verify(mode):
    assert sha(HERE/'Agreement.json')==AGREEMENT
    doc,events,rows=v['reconcile'](False)
    crosscheck(events,rows)
    print('Matched independent groups and all eight eligibility profiles.')
    if mode=='audit':
        for line in lines(rows):
            print(line)
        return
    report=(HERE/'Review.md').read_text(encoding='utf-8').replace('−','-')
    assert all(line in report for line in lines(rows))
    owners=(HERE/'Owners.md').read_text(encoding='utf-8')
    assert len(set(OWNERS))==len(OWNERS)==10 and all('| '+owner+' |' in owners for owner in OWNERS)
    for path in HERE.rglob('*.md'):
        for link in re.findall(r'\]\(([^)]+)\)',path.read_text(encoding='utf-8')):
            if link!='Release.json':
                assert (path.parent/link).exists(),(path,link)
    files={p.relative_to(HERE).as_posix():sha(p) for p in sorted(HERE.rglob('*'))
           if p.is_file() and p.name!='Release.json'}
    metrics={}
    for window in ('full','restart'):
        part=[r for r in rows if r['window']==window]
        assert len(part)==4
        metrics[window]={name:sum(r[name]>0 for r in part)
                         for name in ('gap','median_gap','pick_net','nonzec_gap','nonzec_pick_net')}
        metrics[window].update(matched=sum(r['matched'] for r in part),
                               refused=sum(r['failed_with_peers'] for r in part),
                               sole=sum(r['sole'] for r in part),none_fit=sum(r['no_eligible'] for r in part))
    result=dict(historical=True,portfolio=False,passed=doc['passed'],new_quote_pairs=0,
                new_market_evidence=0,accepted_for_live_use=False,agreement=AGREEMENT,
                key=['window','feed','micro'],decision_key=['feed','micro','decision'],
                term_key=['feed','micro','decision','symbol'],verified=doc['verified'],types=doc['types'],
                original_days=487,restart_days=122,overlapping=True,summary=metrics,
                reused=doc['reused'],new_historical_calculations=doc['newly_priced'],
                repeated_restart_calculations=0,owners=OWNERS,files=files)
    print('Release.json',save('Release.json',pack(result),mode=='create'))


if __name__=='__main__':
    assert sys.argv[1:] in ([],['audit'],['create'])
    verify(sys.argv[1] if len(sys.argv)>1 else 'check')
