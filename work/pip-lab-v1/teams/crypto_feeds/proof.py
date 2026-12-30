"""PIP-231 illustrative counts and price checks. Offline. No market connections."""
from decimal import Decimal as D
import json
import sys

def batches(n, size):
    assert type(n) is int and n >= 0 and type(size) is int and size > 0
    return (n + size - 1) // size

def priced(budget):
    ask, bid, step, fee = map(D, ('1.0025','0.9975','0.001','0.001'))
    minimum = D('0.55')
    units = (budget // (step * ask * (1 + fee))) * step
    debit = units * ask * (1 + fee)
    assert debit <= budget < (units + step) * ask * (1 + fee)
    fields = dict(budget=budget, qty=units, debit=debit,
                  remainder=budget-debit, buy_gross=ask*units,
                  quoted_spread_bp=20000*(ask-bid)/(ask+bid),
                  min_buy=ask*units >= minimum, ask_depth=units <= 5000)
    for name, test in [('now',bid), ('stress',bid*D('0.85'))]:
        gross = units * test
        enough = units <= 100
        ok = gross >= minimum and enough and fields['min_buy'] and fields['ask_depth']
        fields[name] = dict(illustrative_gross=gross, min_sale=gross >= minimum,
                            bid_depth=enough, passed=ok, net=gross*(1-fee)-debit if ok else None)
    return fields

def proof():
    layers = {label:{n:batches(n, size) for n in (1000,2000,3000)} for label,size in
              [('dex_known_per_chain',30),('ray_pool_pages',1000),
               ('coinlore_rows',100),('coingecko_rows',250)]}
    layers['dex_three_chains'] = sum(batches(x,30) for x in (999,998,3))
    layers['metered_cmc_credits'] = {
        days:{period:days * (1440//period) * batches(2000,250) for period in (1,30)}
        for days in (30,31)
    }
    small, large = (priced(D(x)) for x in ('0.62','3100'))
    assert all(batches(x,30) == y for x,y in ((0,0),(1,1),(29,1),(30,1),(31,2)))
    assert layers['dex_known_per_chain'][2000] == 67
    assert layers['dex_three_chains'] == 69
    assert layers['metered_cmc_credits'][31][30] == 11904
    assert small['quoted_spread_bp'] == 50
    assert small['now']['passed'] and small['now']['net'] < 0
    assert not small['stress']['min_sale'] and small['stress']['net'] is None
    assert large['ask_depth'] and not large['now']['bid_depth']
    assert large['now']['net'] is None and large['stress']['net'] is None
    return dict(synthetic=True, counts=layers, small=small, large=large)

if __name__ == '__main__':
    if not (__debug__ and sys.version_info[:2] == (3,12)):
        raise RuntimeError('Use Python 3.12 without optimization')
    print(json.dumps(proof(),ensure_ascii=True,indent=2,sort_keys=True,default=str))
