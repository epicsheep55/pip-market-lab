"""Additional checks, using only the independent code, on the same in-memory inputs."""
from check import (D, FUNDS, INITIAL, CHARGES, PAY, HERE, after_trade, amount, budget, compound,
                   factors, factors_for, hashlib, json, net_path, prod, reserve, sys)


def h1(row):
    if 'direct' in row:
        return factors([row['direct']])[0]
    return prod(factors(row['monthly']))


def postponed(row, fee):
    opening = net_path(factors(row['annual']), fee)[-1]
    n, balance = reserve(opening, fee[0])
    assert n == 12
    cash = n * PAY
    net = compound(balance, h1(row), fee) + (n - 6) * PAY
    retained = compound(opening, h1(row), fee)
    monthly = []
    for m in factors(row['monthly']):
        cash -= PAY
        balance = compound(balance, m, fee)
        monthly.append(balance + cash)
    assert cash == 24000
    return dict(opening=amount(opening), earmarked=amount(n * PAY), spent=amount(6 * PAY),
                cash_left=amount(cash), june_wealth=amount(net), versus_opening=amount(net - opening),
                investment_gain=amount(net + 6 * PAY - opening),
                difference_after_payments=amount(retained - net - 6 * PAY),
                nport_min_wealth=amount(min(monthly)), nport_min_month=monthly.index(min(monthly)) + 1,
                nport_wealth_vs_opening=amount(min(monthly) - opening),
                nport_june_vs_primary=amount(monthly[-1] - net))


def market(row, fee):
    def value(growth):
        return amount(compound(after_trade(INITIAL, fee), growth, fee))
    a = prod(factors(row['market']))
    b = factors([row['market_h1']])[0]
    result = dict(years_6_10=value(a), half_only=value(b), from_2021_through_june=value(a * b))
    if 'market_cagr' in row:
        g, = factors([row['market_cagr']])
        result['ten_year_estimate'] = [value((g + i * D('0.00005'))**10) for i in (-1, 0, 1)]
    return result


def edge(row, years):
    base = factors(row['annual'])
    series = [g - D('0.00004') if i in years else g for i, g in enumerate(base, 2016)]
    assert all(round(x, 4) == round(y, 4) for x, y in zip(series, base))
    tests = []
    for end, length, y in [(i, 5, v) for i, v in enumerate(row['rolling'], 5)] + [
            (10, 3, row['three']), (10, 10, row['check'][2])]:
        yhat = (prod(series[end-length:end]) ** (D(1) / length) - 1) * 100
        tests.append(dict(year=end + 2015, length=length, matches=round(yhat, 2) == y,
                          difference_bp=float(round(100 * (yhat - y), 6))))
    charge = CHARGES['base']
    net = after_trade(INITIAL, charge)
    for i, factor in enumerate(series[:9], 2016):
        net = compound(net, factor, charge)
        if 2020 <= i < 2024:
            _, net = reserve(net, charge[0])
    return dict(perturbed=years, reported_years_match=True, secondary=tests,
                all_match=all(v['matches'] for v in tests), before_last_reserve=amount(net),
                headroom=amount(net - 52001), **budget(series, charge))


def yearly_bounds(row, fee):
    interval = [after_trade(INITIAL, fee)] * 2
    feasible = [[]]
    for i, annual in enumerate(factors(row['annual'])[:9], 2016):
        interval = [compound(v, annual + eps, fee)
                    for v, eps in zip(interval, [D('-0.00005'), D('0.00005')])]
        if i < 2020:
            continue
        possible = [reserve(v, fee[0])[0] for v in interval]
        feasible = [s + [count] for s in feasible for count in range(possible[0], possible[1] + 1)]
        if i < 2024:
            assert possible[0] == possible[1]
            interval = [reserve(v, fee[0])[1] for v in interval]
    return dict(possible=feasible, lowest=sum(feasible[0]), highest=sum(feasible[-1]))


def rebalance_costs(table, fee, lag):
    fac, changes, _ = factors_for(table, lag, 11)
    marked = net_path(fac, fee, changes)
    # The trade-induced drop in net liquidation equals (1-rate) times
    # the two side charges in gross exposure dollars.
    charges = {k: (marked[k] - after_trade(marked[k], fee)) / (1 - fee[1]) for k in changes}
    return {str(n): amount(sum(v for i, v in charges.items() if i < n)) for n in (10, 11)}


def run(rows):
    table = {k: factors(row['annual']) + [h1(row)] for k, row in rows.items()}
    a = {'rounding': [edge(rows['MTUM'], years)
                      for years in ([], [2016, 2017, 2018], [2016, 2017, 2024])]}
    assert [e['all_match'] for e in a['rounding']] == [True, False, True]
    assert [e['paid'] for e in a['rounding']] == [17, 16, 16]
    for key, fee in CHARGES.items():
        a[key] = dict(late={k: postponed(rows[k], fee) for k in FUNDS},
                      market={k: market(rows[k], fee) for k in ('MTUM', 'IVV')},
                      switch_charges={str(lag): rebalance_costs(table, fee, lag) for lag in (1, 2)})
        if key != 'zero':
            a[key]['annual_bounds'] = {k: yearly_bounds(rows[k], fee) for k in FUNDS}
    return a


if __name__ == '__main__':
    rows = json.load(sys.stdin, parse_int=D, parse_float=D)
    out = run(rows)
    out['hashes'] = {str(k): hashlib.sha256((HERE / k).read_bytes()).hexdigest()
                     for k in ('extra.py', 'check.py', 'Challenges.md', '../late_start/Plan.md', 'Audit.json')}
    out['hashes']['inputs'] = hashlib.sha256(json.dumps(
        rows, sort_keys=True, default=str, separators=(',', ':')).encode()).hexdigest()
    print(json.dumps(out, indent=2))
