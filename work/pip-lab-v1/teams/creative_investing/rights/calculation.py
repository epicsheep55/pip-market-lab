"""PIP-270. Offline USD thought experiments. No API, account or network."""
import argparse
from decimal import Decimal as D, ROUND_CEILING, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
START = D(40000)
TARGET = D(4000)
ROOT = 'https://marketplace.royaltyexchange.com/'
CASES = {
    'tv_film': dict(price=7000, ltm=1314, date='2021-06-05', expiry='2031-06-05',
                    years=[2673, 4235, 3668, 2826], excluded_2026=2223,
                    sources=[ROOT+'listings/3978/', ROOT+'listings/4140/']),
    'gospel': dict(price=5050, ltm=1671, date='2019-06-24', expiry='2029-06-24',
                   years=[247, 310, 301, 252], excluded_2026=145,
                   sources=[ROOT+'auctions/contemporary-christian-gospel-collection/',
                            ROOT+'listings/2811/', ROOT+'listings/3964/'])
}
# Fee charged per funded lot, per positive quarter and on cash conversion.
# The 10% case is a separate withholding sensitivity requested by the reviewer.
COSTS = {
    'venue_only': (D(0), D(0), D(0), D(0)),
    'base': (D(25), D(10), D('.005'), D('.25')),
    'double_friction': (D(50), D(20), D('.01'), D('.25')),
    'withholding_only_10pct': (D(25), D(10), D('.005'), D('.10'))
}


def rounded(d):
    return float(d.quantize(D('0.01'), rounding=ROUND_HALF_UP))


def per_case(case, costs):
    funding, collection, fx, reserve = costs
    retained = 1 - fx - reserve
    price, ltm = D(case['price']), D(case['ltm'])
    venue = max(D('500'), price * D('.01'))
    basis = (price + venue) * (1 + fx) + funding
    idle = START - basis
    assert idle >= 0 and basis > 8

    def collect(year):
        return D(year) * retained - 4 * collection if year else D(0)

    def project(change):
        gross = [ltm * (1-change)**i if change is not None else D(0)
                 for i in range(10)]
        payments = [collect(x) / 4 for x in gross for _ in range(4)]
        # A tiny receipt can cost more than it pays. Debit the difference from cash.
        assert all(idle + sum(payments[:j]) >= 0 for j in range(1,41))
        remaining = basis
        paid_back = None
        for quarter, cash in enumerate(payments, 1):
            remaining -= cash
            if remaining <= 0 and paid_back is None:
                paid_back = quarter
        term_profit = sum(payments) - basis
        assert abs(remaining + term_profit) < D('0.00000001')
        multiple = (int((120 * TARGET / term_profit).to_integral_value(rounding=ROUND_CEILING))
                    if term_profit > 0 else None)
        if multiple:
            assert (multiple-1) * term_profit < 120*TARGET <= multiple*term_profit
        return dict(gross_10y=rounded(sum(gross)), receipts_after_costs_10y=rounded(sum(payments)),
                    profit_10y=rounded(term_profit), average_profit_per_month=rounded(term_profit/120),
                    account_cash_at_expiry=rounded(START+term_profit), payback_quarter=paid_back,
                    loss_months_after_entry=sum(x < 0 for x in payments), worst_month_after_entry=rounded(min([D(0)]+payments)),
                    months_meeting_4000_cash_in= sum(x >= TARGET for x in payments),
                    year1_receipts=rounded(sum(payments[:4])),
                    first_12_months_cash_in=[rounded(payments[j//3]) if j%3==2 else 0 for j in range(12)],
                    liquid_cash_month12=rounded(idle+sum(payments[:4])),
                    liquid_cash_month16=rounded(idle+sum(payments[:5])),
                    equivalent_lots_for_480k_surplus=multiple,
                    equivalent_cost_for_480k_surplus=rounded(multiple*basis) if multiple else None)

    years = case['years']
    selected = [collect(z) for z in years]
    annual_break_even = (basis/10+4*collection) / retained
    assert abs(10*collect(annual_break_even)-basis) < D('0.000001')
    if collect(ltm)*10 > basis:
        lo, hi = D('0'), D('0.25')
        while sum(collect(ltm*(1-hi)**i) for i in range(10)) > basis:
            hi += D('.01')
        for _ in range(70):
            mid = (lo + hi) / 2
            if sum(collect(ltm*(1-mid)**i) for i in range(10)) > basis:
                lo = mid
            else:
                hi = mid
        decline_threshold = rounded(100*mid)
    else:
        decline_threshold = None
    return dict(buyer_fee=rounded(venue), entry=rounded(basis), idle_cash=rounded(idle),
                gross_annual_break_even_10y=rounded(annual_break_even),
                gross_annual_for_480k_surplus_10y=rounded(annual_break_even+12*TARGET/retained),
                break_even_annual_decay_percent=decline_threshold,
                scenarios={k:project(v) for k,v in [('flat',D('0')), ('decay10',D('.10')),
                                                     ('decay25',D('.25')), ('zero',None)]},
                selected_years_proxy=dict(years='2022-2025', reported_gross=sum(years),
                    after_costs_by_year=[rounded(x) for x in selected],
                    receipts_after_costs=rounded(sum(selected)),
                    less_full_entry=rounded(sum(selected)-basis),
                    strongest_year=2022+years.index(max(years)),
                    excluding_strongest_less_full_entry=rounded(sum(selected)-max(selected)-basis)))


def generate():
    outputs = {asset:{model:per_case(item, costs) for model,costs in COSTS.items()}
               for asset,item in CASES.items()}
    basis = D(str(outputs['gospel']['base']['entry']))
    selling = {}
    for fee in [D(0), D('.15')]:
        proceeds = D(4050)*(1-fee)
        selling[str(fee)] = dict(sale_net_before_bank_tax=rounded(proceeds),
                                 net_interim_receipts_needed=rounded(basis-proceeds))
    # Additional identities using independent closed forms.
    for key,item in CASES.items():
        base = outputs[key]['base']
        independent_cost = D(item['price']) * D('1.005') + D('527.5')
        assert base['entry'] == rounded(independent_cost)
        for rate, spec in [(D('.10'),'decay10'),(D('.25'),'decay25')]:
            gross = D(item['ltm']) * (1 - (1-rate)**10)/rate
            assert base['scenarios'][spec]['profit_10y'] == rounded(gross*D('.745')-400-independent_cost)
        assert base['scenarios']['zero']['account_cash_at_expiry'] == base['idle_cash']
        assert all(s['months_meeting_4000_cash_in'] == 0 for s in base['scenarios'].values())
    assert outputs['tv_film']['base']['selected_years_proxy']['less_full_entry'] > 0
    assert outputs['tv_film']['base']['selected_years_proxy']['excluding_strongest_less_full_entry'] < 0
    assert outputs['gospel']['base']['selected_years_proxy']['less_full_entry'] < 0
    return dict(task='PIP-270', owner='rights', as_of='2026-12-29 UTC', currency='USD',
                method='Two retrospective cases. Alternate uses of one account. No verified investor proceeds.',
                conclusion='Research only. No dependable income or repeatable edge established.',
                account=40000, pilot_affordable=False, historical_catalogs=2,
                actual_payments_verified=0, simulated_trades=0, actual_trades=0,
                exit_value_before_expiry=None, assumed_terminal_asset_value=0,
                terms=CASES, cost_fields=['funding','per_paid_quarter','fx_rate_each_direction','gross_reserve_rate'],
                modeled_costs={k:list(map(float,v)) for k,v in COSTS.items()},
                results=outputs, gospel_resale_date='2021-01-22',
                gospel_resale_price=4050, gospel_seller_fee_sensitivity=selling,
                hashes={n:sha256((HERE/n).read_bytes()).hexdigest() for n in ['Scope.md','calculation.py']})


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--check',action='store_true')
    args = parser.parse_args()
    result = generate()
    path = HERE/'Summary.json'
    if args.check:
        assert json.loads(path.read_text(encoding='utf-8')) == result
        print('Verified arithmetic assertions, hashes and summary consistency.')
    else:
        path.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    for k, data in result['results'].items():
        print(k, json.dumps(data['base']))
        for name, row in data.items():
            print(name, row['selected_years_proxy']['less_full_entry'], row['scenarios']['flat']['profit_10y'])
    print(result['gospel_seller_fee_sensitivity'])
