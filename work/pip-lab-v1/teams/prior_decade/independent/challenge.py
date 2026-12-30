"""Additional checks on registered costs, hashes and rounding sensitivity."""

import json
import re
import sys
from datetime import UTC, datetime
from itertools import product
from dataclasses import replace
from verify_action import (read, table, sources, match, cents, F, FEES, SEED,
                           FILES, HERE, GROUPS, Merger, Position)


def validate_locks():
    checks = 0
    def lockstamp(name):
        nonlocal checks
        receipt = json.loads(read(name))
        for file, sha in receipt.get('files', {}).items():
            read(file)
            assert FILES[file] == sha, file
            checks += 1
        return datetime.fromisoformat(receipt['utc'])
    frozen = lockstamp('Freeze.json')
    membership = lockstamp('Membership.json')
    assert membership < lockstamp('ActionLock.json') < lockstamp('ScoreLock.json')
    query_count = 0
    for block, years in GROUPS.items():
        assert frozen < lockstamp(block+'/SelectionLock.json') < membership
        expected = []
        for y in years:
            d = f'{y}-12-29' if y == 2006 else f'{y}-12-30'
            expected.append(f'best performing S&P 500 stocks of {y} after:{y}-11-30 before:{d}')
            expected.append(f'"S&P 500" "best" stocks "December" {y} year to date top 10 before:{d}')
            if y != 2012:
                expected.append(f'"S&P 500" biggest gainers top stocks {y} after:{y}-11-30 before:{d}')
        found = re.findall(r'`([^`\n]*before:20[0-9-]+)`', read(block+'/Search.md'))
        assert found == expected, block
        query_count += len(found)
    return checks, query_count


def confirm_slots(assets):
    slots = table('Slots.csv', ('year', 'bps', 'rank'))
    assert set(slots) == set(product(range(2006,2016), [5,20], [1,2,3]))
    for (year, bps, rank), row in slots.items():
        fee = F(bps,10000)
        asset = assets[year][rank-1]
        metrics = {k:v for k,v in row.items() if k not in ('year','bps','rank')}
        if asset is None:
            assert metrics.pop('method') == 'missing' and not any(metrics.values())
            continue
        assert metrics.pop('ticker') == asset.label
        deployed = (SEED/3-1)/(1+fee)
        net = asset.proceeds(SEED/3,fee)
        if isinstance(asset,Merger):
            assert metrics.pop('method') == 'merger'
            ex = asset.exchange(SEED/3,fee)
            forced = ex.cash + ex.fraction_payment
            sale = ex.sale
            prop = ex.cash + (ex.residual + ex.delivered)*asset.last_price*(1-fee)-1
        else:
            assert metrics.pop('method') == 'ratio'
            forced, sale, prop = F(0), deployed*asset.factor, net
        factor = F(metrics.pop('gross_factor'))
        assert abs(factor-(forced+sale)/deployed) <= F(1,2*10**12)
        expected = dict(invested=deployed,buy_cost=SEED/3-deployed,forced_cash=forced,
                        gross_sale=sale,sell_cost=1+sale*fee,net=net,
                        net_gain=net-SEED/3,proportional_net=prop)
        assert set(metrics) == set(expected)
        for key, n in expected.items():
            assert F(metrics[key])*100 == cents(n), (year, bps, rank, key)
    return len(slots)*11


def confirm_bounds(assets, market):
    inputs = table('late/Outcomes.csv', ('signal_year','rank'))
    rows = {}
    for y, index in market.items():
        for fee in FEES:
            bounds = [Position('index',index.factor + d*F('0.00005')).proceeds(SEED,fee)
                      for d in [-1,1]]
            row = dict(three_low=None,three_high=None,omit_low=None,omit_high=None,
                       index_low=min(bounds),index_high=max(bounds),stable_omission=None,
                       strict_coverage=0)
            rows[y,int(10000*fee)] = row
            if y != 2013:
                assert not any(assets[y])
                continue
            ordinary, stressed, omitted = [], [], set()
            # Independently perturb all six endpoints and recompute the ranking each time.
            for offsets in product([F('-0.005'), F('0.005')], repeat=6):
                values = {}
                for i, original in enumerate(assets[y]):
                    raw = inputs[y-1,i+1]
                    x = F(raw['start']) + offsets[2*i]
                    z = F(raw['end']) + offsets[2*i+1]
                    new = (replace(original,open_price=x,last_price=z) if isinstance(original,Merger)
                           else replace(original,factor=z/x))
                    values[new.label] = (new.rank_factor(SEED/3,fee),new.proceeds(SEED/3,fee))
                best = min(values,key=lambda name: (-values[name][0],name))
                omitted.add(best)
                total = sum(net for _,net in values.values())
                ordinary.append(total)
                stressed.append(total - values[best][1] + SEED/3)
            assert omitted == {'WHR'}
            row.update(three_low=min(ordinary),three_high=max(ordinary),
                       omit_low=min(stressed),omit_high=max(stressed),stable_omission=1)
    return match(table('Bounds.csv',('year','bps')),rows)


def main():
    assert __debug__ and sys.version_info[:2] == (3,12)
    selected, assets, index = sources()
    checks, count = validate_locks()
    assert [name for name in selected.values() if name] == ['PHM','S','WHR']
    matched = dict(slots=confirm_slots(assets),bounds=confirm_bounds(assets,index))
    read('independent/challenge.py')
    result = dict(utc=datetime.now(UTC).isoformat(), python=sys.version.split()[0],
                  lead_lock_entries=checks, membership_queries=count, matches=matched,
                  endpoint_combinations_per_cost=64, complete_without_updated_article=0,
                  sha256=FILES)
    print(checks,count,matched)
    if '--save' in sys.argv:
        (HERE/'Challenge.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')


if __name__ == '__main__':
    main()
