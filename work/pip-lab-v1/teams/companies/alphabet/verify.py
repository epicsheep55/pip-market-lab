"""PIP-224. Reproduce accounting ratios from local public-source transcriptions."""
import hashlib
import json
import sys
from datetime import date
from decimal import Decimal as D, getcontext
from pathlib import Path

HERE = Path(__file__).resolve().parent
getcontext().prec = 42
# Each original earnings release full-year column, independently of 10-K column order.
# Revenue, operating income, net income, operating cash, cash purchases, diluted shares, SBC.
RELEASE = {
    2022: [282836, 74842, 59972, 91495, 31485, 13159, 19362],
    2023: [307394, 84293, 73795, 101746, 32251, 12722, 22460],
    2024: [350018, 112390, 100118, 125299, 52535, 12447, 22785],
    2025: [402836, 129039, 132170, 164713, 91447, 12230, 24953],
}

def need(cond, issue):
    if not cond:
        raise ValueError(issue)

def ratio(x,y):
    return D(x) / D(y)

def fmt(v):
    return format(v, '.6f')

def fcf(row):
    return row['cfo'] - row['capex']

def compute(doc):
    fields = ['revenue','operating_income','net_income','cfo','capex','diluted_shares','sbc']
    need(doc['prior_column_fields'] == fields and doc['original_pair_differences'] == [], 'fields or pairs')
    years = doc['years']
    need([r['year'] for r in years] == list(RELEASE), 'annual sequence')
    result, prior = [], None
    for r in years:
        year = r['year']
        need(r['end'] == f'{year}-12-31' and
             date.fromisoformat(r['end']) < date.fromisoformat(r['released']) < date.fromisoformat(r['filed']), 'publication')
        need(all(type(r[x]) is int and r[x]>0 for x in fields), 'integer inputs')
        need([r[f] for f in fields] == RELEASE[year], 'release comparison')
        need(r['search']+r['youtube']+r['network'] == r['ads'], 'advertising')
        need(r['ads']+r['subscriptions_platforms_devices']+r['cloud']+r['other_bets']+r['hedges'] == r['revenue'], 'revenue')
        need(r['operating_income']+r['other_income']-r['tax'] == r['net_income'], 'earnings')
        need(r['basic_shares']+r['dilutive_supplement'] == r['diluted_shares']
             == r['diluted_class_a_as_converted']+r['diluted_class_c'], 'class conversion')
        v = {'year':year, 'free_cash_millions':fcf(r)}
        for k in ('operating_income','net_income','capex','cfo','ads','cloud','search','sbc'):
            v[k+'_as_pct_revenue'] = fmt(100*ratio(r[k],r['revenue']))
        v['gross_margin_pct'] = fmt(100*ratio(r['revenue']-r['cost_of_revenue'],r['revenue']))
        v['fcf_margin_pct'] = fmt(100*ratio(fcf(r),r['revenue']))
        v['capex_as_pct_cfo'] = fmt(100*ratio(r['capex'],r['cfo']))
        v['fcf_per_diluted_share'] = fmt(ratio(fcf(r),r['diluted_shares']))
        if prior is not None:
            need([prior[f] for f in fields] == doc['as_filed_previous_year_by_10k'][str(year)],'prior comparison')
            for k in fields+['ads','cloud','search']:
                v[k+'_growth_pct'] = fmt(100*(ratio(r[k],prior[k])-1))
            v['fcf_growth_pct'] = fmt(100*(ratio(fcf(r),fcf(prior))-1))
            v['fcf_per_share_growth_pct'] = fmt(100*(ratio(fcf(r)*prior['diluted_shares'],fcf(prior)*r['diluted_shares'])-1))
            v['operating_margin_change_bp'] = fmt(10000*(ratio(r['operating_income'],r['revenue'])-ratio(prior['operating_income'],prior['revenue'])))
            v['annual_checks'] = [r['revenue']>prior['revenue'],
                r['operating_income']*prior['revenue']>=prior['operating_income']*r['revenue'],
                fcf(r)>0 and fcf(r)*prior['diluted_shares']>fcf(prior)*r['diluted_shares']]
            v['illustrative_3pct_boundary_usd'] = fmt(ratio(fcf(r)*100,3*r['diluted_shares']))
            v['price_pass'] = None
        result.append(v)
        prior = r
    u = doc['separate_update']
    nine, prior_nine = u['latest_nine_months'],u['prior_nine_months']
    ttm = fcf(prior)-fcf(prior_nine)+fcf(nine)
    need(u['excluded_from_annual_rule'] is True and ttm == u['reported_ttm_free_cash_flow'], 'interim bridge')
    return {'periods':result,'calendar_ytd_2025_fcf_millions':fcf(prior_nine),'calendar_ytd_2026_fcf_millions':fcf(nine),
            'ttm_2026_09_30_fcf_millions':ttm, 'through_2026_09_growth_pct':
            {k:fmt(100*(ratio(nine[k],prior_nine[k])-1)) for k in ('revenue','operating_income','cfo','capex','diluted_shares')}}

def main():
    need(sys.version_info[:2] == (3,12), 'Python 3.12')
    need(sys.argv[1:] in ([],['--publish']), 'unknown command')
    b = (HERE/'Facts.json').read_bytes()
    d = compute(json.loads(b))
    d['source_sha256'] = hashlib.sha256(b).hexdigest()
    out = (json.dumps(d,ensure_ascii=True,indent=2,allow_nan=False)+'\n').encode('ascii')
    f = HERE/'Metrics.json'
    if sys.argv[1:]:
        with f.open('xb') as stream:
            stream.write(out)
    need(f.read_bytes() == out, 'saved values')
    print('Verified four annual columns, 21 comparative fields, share classes, cash and trailing period.')
    print('Metrics.json', hashlib.sha256(out).hexdigest())
if __name__=='__main__':
    main()
