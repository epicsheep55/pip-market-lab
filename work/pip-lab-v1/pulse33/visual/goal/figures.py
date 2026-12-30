"""Check visible historical figures against the two earlier sealed studies."""
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import json,re

BASE=Path(__file__).resolve().parents[2]
SOURCES={
    'ideas/Result.json':'a4b2cfc48ad924207c478e8a4d752f185b3ee3d5d8164fa794457ae119f9c5c1',
    'evidence50/roadmap/Result.json':'f237f618ba3a08573fee7481a9c8bb7f5d17cfa4a8dc230ae625cd07adda4643',
}

def load(key):
    raw=(BASE/key).read_bytes()
    assert sha256(raw).hexdigest()==SOURCES[key],key
    return json.loads(raw,parse_float=Decimal)

FIRST='c8085eacc8c5f4f52a3a838396689e54f880dda01c3b7d0d0a7c7219beeb8cde'
SECOND='f9db7ea5ffa3ccd46d38ff50e0026ca024857ec42e192df6fd1dfa258abc66e9'

def check(state,targets,candidate):
    data=load('ideas/Result.json')
    external=load('evidence50/roadmap/Result.json')['usd']
    cases=external['target_average']
    rows=[external[k] for k in ('target_average','stock_standard','stock_stress')]
    assert tuple((r['numerator'],r['denominator'])for r in rows)==targets
    assert cases['withheld']==2 and cases['cash_controls']==8
    accounts=data['accounts']['40000']
    base=accounts['standard']
    late=accounts['standard_late']
    charges=data['assumptions']['charges']
    assert data['orders']==data['assumptions']['withdrawals']==0
    start=data['window']['start'][:4]
    end=data['window']['end'][:4]
    restart=data['window']['late_start'][:4]
    words=' '.join(state['copy'].split())
    assert f'January {start}'in words and f'June {end}'in words and f'January {restart}'in words, 'historical windows changed'
    assert re.search(r'\b(?:two|2) (?:more )?crypto cases\b',words,re.I),'missing unresolved cases'
    assert re.search(r'\b(?:no|zero) sales\b',words,re.I),'missing separate $8 case'
    caption=' '.join(state['summary'].split())
    if candidate==FIRST:
        assert caption=='$4,000 monthly goal 0 of 34 completed tests averaged the target'
        expected=['$4,000',*targets[0]]
    else:
        assert caption=='Growth from $40,000 0 of 34 completed tests averaged $4,000 a month'
        expected=['$40,000',*targets[0],'$4,000']
    percentages=candidate not in (FIRST,SECOND)
    expected.extend([*targets[0],'$4,000','$40,000',cases['denominator']-cases['cash_controls'],
              cases['cash_controls']])
    if re.search(r'\b2 (?:more )?crypto cases\b',words,re.I):expected.append(cases['withheld'])
    expected.extend([1,'$1','$4,000',start,end])
    avg=lambda record:f"${record['average_monthly_net']:,.2f}"
    draw=lambda record:f"{record['drawdown_pct']:.2f}%"
    for i,k in enumerate(('standard','stress'),1):
        x=accounts[k]['strategy']
        assert (x['months_at_least_4000'],x['months'])==targets[i]
        assert avg(x)=='$'+rows[i]['mean_usd']
        expected.extend(targets[i])
        if percentages:
            fraction=Decimal(x['months_at_least_4000'])/x['months']
            assert f"{fraction*100:.4f}"==f"{rows[i]['percent']:.4f}"
            percent=f"{fraction:.1%}"
            assert percent+' of months' in state['rows'][i]['value'],('stale monthly percentage',k,percent)
            expected.append(percent)
        expected.extend([avg(x),x['losing_months'],f"${charges[k]['fixed']:g}".removesuffix('.0'),f"{charges[k]['rate_bp']/100:.2f}%"])
    expected.extend([500,avg(base['spy']),draw(base['spy']),draw(base['strategy']),restart,
              avg(late['strategy']),late['strategy']['months'],avg(late['spy']),'$4,000',late['strategy']['months_at_least_4000'],'$8'])
    tokens=re.findall(r'[−-]?\$?\b\d+(?:,\d{3})*(?:\.\d+)?%?',words)
    correct=list(map(str,expected))
    assert tokens==correct,('historical numbers changed, review source or display',tokens,correct)
    return dict(pins=SOURCES,checked_numbers=len(tokens),all_visible_numbers=tokens)
