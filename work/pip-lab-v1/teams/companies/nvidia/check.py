"""PIP-224. Offline NVIDIA annual filing checks on described annual inputs."""
import datetime as dt
import json
import sys
import hashlib
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path

HERE = Path(__file__).resolve().parent
RAW = (HERE/'Facts.json').read_bytes()
FACTS = json.loads(RAW, parse_float=D)
# Separate readings of GAAP full-year figures in issuer earnings releases.
# Order is revenue, operating income, net income, gross % (one decimal), diluted EPS.
IR = {2023:(26974,4224,4368,'56.9','1.74'),
      2024:(60922,32972,29760,'72.7','11.93'),
      2025:(130497,81453,72880,'75.0','2.94'),
      2026:(215938,130387,120067,'71.1','4.90')}
# Date of form and individual year-end from SEC index.
DATES = {2023:('2023-01-29','2023-02-24'),2024:('2024-01-28','2024-02-21'),
         2025:('2025-01-26','2025-02-26'),2026:('2026-01-25','2026-02-25')}

def quant(n, places=2):
    return f'{n.quantize(D(1).scaleb(-places), rounding=ROUND_HALF_UP):.{places}f}'

def pct(a, b):
    return quant(D(a)*100/D(b))

def growth(a,b):
    return pct(a-b,b)

def cash(a):
    return a['cfo']-a['capex']

def main():
    if not __debug__ or sys.version_info[:2] != (3,12):
        raise RuntimeError('Use Python 3.12 with assertions enabled')
    years=FACTS['years']
    assert [y['year'] for y in years]==list(IR)
    assert [a['year'] for a in FACTS['as_filed_pairs']]==list(IR)[1:]
    output=[]
    for i,a in enumerate(years):
        year=a['year']
        assert (a['end'],a['filed'])==DATES[year]
        assert a['end']<a['released']<=a['filed']
        assert all(a[k].startswith('https://www.sec.gov/Archives/edgar/data/1045810/') for k in ('source','index'))
        assert a['release'].startswith('https://investor.nvidia.com/news/')
        r,o,ni,gm,eps=IR[year]
        assert [a[k]for k in ('revenue','operating_income','net_income')]==[r,o,ni]
        assert r-a['cost_of_revenue']-a['operating_expenses']==o
        assert a['pretax_income']-a['tax_expense']==ni
        assert gm==quant(D(100)*(r-a['cost_of_revenue'])/r,1)
        assert a['basic_shares_as_filed']<=a['diluted_shares_as_filed']
        assert a['diluted_shares_as_filed']*a['split_factor_to_common']==a['diluted_shares']
        assert a['diluted_eps_as_filed']==D(eps)
        assert quant(D(ni)/a['diluted_shares_as_filed'])==eps
        assert a['capex']>0 and a['principal_paid']>0
        assert all(n>=10 for n in a['direct_customer_revenue_pct_10plus'])
        assert sum(a['direct_customer_revenue_pct_10plus'])<=100
        row=dict(year=year,operating_margin_pct=pct(o,r),gross_margin_pct=pct(r-a['cost_of_revenue'],r),
            net_margin_pct=pct(ni,r),cfo_margin_pct=pct(a['cfo'],r),cash_less_purchases=cash(a),
            cash_less_purchases_margin_pct=pct(cash(a),r),issuer_fcf=cash(a)-a['principal_paid'],
            cash_per_common_unit=quant(D(cash(a))/a['diluted_shares'],6),
            capex_ratio_pct=pct(a['capex'],r),sbc_ratio_pct=pct(a['sbc'],r),
            data_center_mix_pct=pct(a['data_center'],r))
        if i:
            b=years[i-1]
            assert (dt.date.fromisoformat(a['end'])-dt.date.fromisoformat(b['end'])).days==364
            pair=FACTS['as_filed_pairs'][i-1]
            assert pair['source']==a['source']
            f=pair['common_basis_factor']
            assert f==a['split_factor_to_common']
            for annual,side in [(a,pair['current']),(b,pair['previous'])]:
                for k in ('year','revenue','operating_income','net_income','cfo','capex','sbc','principal_paid'):
                    assert annual[k]==side[k],(year,k)
                assert side['diluted_shares']*f==annual['diluted_shares']
                assert quant(D(side['net_income'])/side['diluted_shares'])==quant(side['diluted_eps'])
            x,y=pair['current'],pair['previous']
            tests=[x['revenue']>y['revenue'],x['operating_income']*y['revenue'] >= y['operating_income']*x['revenue'],
                   cash(x)>0 and cash(x)*y['diluted_shares']>cash(y)*x['diluted_shares']]
            row.update(gaap_growth_pct={k:growth(a[k],b[k]) for k in ('revenue','operating_income','net_income',
                      'cfo','capex','diluted_shares','sbc','data_center')},
                      cash_less_purchases_growth_pct=growth(cash(a),cash(b)),
                      cash_per_share_growth_pct=growth(cash(a)*b['diluted_shares'],cash(b)*a['diluted_shares']),
                      op_margin_change_pp=quant(D(100)*(D(o)/r-D(b['operating_income'])/b['revenue'])),
                      three_accounting_conditions=tests,
                      mechanical_boundary_at_filing=quant(D(cash(x))*100/(3*x['diluted_shares']),6),
                      mechanical_boundary_on_common_basis=quant(D(cash(a))*100/(3*a['diluted_shares']),6),
                      price_filter_tested=False)
        output.append(row)
    summary=dict(facts_sha256=hashlib.sha256(RAW).hexdigest(),rows=output)
    data=(json.dumps(summary,indent=2,ensure_ascii=True)+'\n').encode('ascii')
    note=HERE/'Checked.json'
    if sys.argv[1:]==['save']:
        with note.open('xb')as f:f.write(data)
    elif sys.argv[1:]:
        raise SystemExit('optional one-time save')
    assert note.read_bytes()==data
    print('Matched 4 annual inputs and 3 comparative pairs.',hashlib.sha256(data).hexdigest())
if __name__=='__main__':
    main()
