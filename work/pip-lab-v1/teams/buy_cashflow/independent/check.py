"""Independent checks for PIP-275. Run with Python 3.12 -B. No network."""

from fractions import Fraction as F
from hashlib import sha256
from pathlib import Path
import json
import math

HERE = Path(__file__).resolve().parent


def dollars(x):
    return round(float(x), 2)


def growth_threshold(multiple, target):
    """Constant monthly profit growth starting in month 1, for year one."""
    lower, upper = 0, 3
    for _ in range(100):
        ratio = (lower + upper) / 2
        flow = sum(40000 / 12 / multiple * ratio**m for m in range(1, 13))
        if flow < target:
            lower = ratio
        else:
            upper = ratio
    return round((ratio - 1) * 100, 5)


def countercases():
    result = {}
    for multiple in [3.7, 1.2, 0.4]:
        values = {}
        for label, growth in [('flat', 1), ('growth', 2.31**(1/12))]:
            profit = [40000 / 12 / multiple * growth**month for month in range(1, 17)]
            cash12 = sum(profit[:12])
            cash16 = sum(profit)
            values[label] = {
                'month1': dollars(profit[0]),
                'operating12_eq_cash_no_exit': dollars(cash12),
                'operating13_16': dollars(sum(profit[12:])),
                'operating16_eq_cash_no_exit': dollars(cash16),
                'months_at_least_4k_first12': sum(v >= 4000 for v in profit[:12]),
                'months_at_least_4k_next4': sum(v >= 4000 for v in profit[12:]),
                'full_price_exit_benchmark12': cash12 + 40000 >= 88000,
                'full_price_exit_benchmark16': cash16 + 40000 >= 104000,
                'zero_exit_benchmark12': cash12 >= 88000,
                'zero_exit_benchmark16': cash16 >= 104000,
                'max_multiple12_full_exit': round(multiple * cash12 / 48000, 6),
                'max_multiple12_zero_exit': round(multiple * cash12 / 88000, 6),
            }
        values['profit_growth_required_monthly_pct_12_full_exit'] = growth_threshold(multiple, 48000)
        values['profit_growth_required_monthly_pct_12_zero_exit'] = growth_threshold(multiple, 88000)
        result[str(multiple)] = values
    return result


def starting_cash(wage=40):
    return 40000 - 30000 - 2000 - 25*wage


def earned(month, *, receipts=1200, declining=False, wage=40, costly=False, new=0, cac=90):
    """Closed-form cumulative operating cash from the lead's plan, no stop."""
    total_sales = (receipts * 49 * (1 - F(49, 50)**month)
                   if declining else month * receipts)
    total_added = new * max(0, month-1)
    service_months = new * month * (month-1) // 2
    total_sales += 60 * service_months
    fees = F(1,5) if costly else F(3,20)
    labor = wage * (10 * month + F(service_months,4))
    return total_sales * (1 - fees) - 345 * month - labor - cac * total_added


def closed_form(**params):
    opening = starting_cash(params.get('wage',40))
    months = 16 if params.get('new',0) else 60
    balances = [opening + earned(m, **params) for m in range(0,months+1)]
    fail = next((m for m,b in enumerate(balances) if b < 5000), None)
    served = balances[:fail]
    profits = [b - a for a,b in zip(served, served[1:])]
    # On these paths once the principal is back, earnings never turn negative.
    payout_balance, total_paid = opening, 0
    payouts = []
    for net in profits:
        payout = max(0, min(net, 4000, payout_balance + net - 40000))
        total_paid += payout
        payout_balance += net - payout
        payouts.append(total_paid)
    metrics = {
        'open': opening,
        'first_unserved': fail,
        'floor_shortfall': dollars(5000 - balances[fail]) if fail else 0,
        'first_4k': next((m for m,v in enumerate(profits,1) if v >= 4000),None),
        'recovery': next((m for m,v in enumerate(served) if v >= 40000),None),
        'minimum_cash': dollars(min(served)),
    }
    for horizon in (12,16,60):
        if horizon > months:
            continue
        done = min(horizon, len(profits))
        metrics[str(horizon)] = {
            'cash': dollars(served[done]),
            'operating': dollars(served[done] - opening),
            'loss_months': sum(x<0 for x in profits[:done]),
            'worst': dollars(min(profits[:done])) if done else None,
            'paid': dollars(payouts[done-1]) if done else 0,
        }
    return metrics


def growth_test(cac):
    # For n>=1, month 2 is the tightest early month unless month 3 is lower.
    # From month 4 positive operating profit follows at both tested CACs.
    c12 = 41*66 - 11*cac
    n_min = math.ceil(F(88000 - 10300, c12))
    nmax2 = 2550 // (cac-41)
    nmax3 = 2825 // (2*cac-123)
    n_max = min(nmax2, nmax3)
    candidate = closed_form(new=n_min, cac=cac)
    assert (candidate['first_unserved'] is None) == (n_min <= n_max)
    assert closed_form(new=n_max, cac=cac)['first_unserved'] is None
    assert closed_form(new=n_max+1, cac=cac)['first_unserved'] is not None
    assert closed_form(new=n_min-1, cac=cac)['12']['cash'] < 88000
    return dict(first_sufficient_ignoring_floor=n_min,
                max_affordable=n_max, at_first_sufficient=candidate,
                max_affordable_cash12=closed_form(new=n_max, cac=cac)['12']['cash'])


def calculate():
    specs = {
        'flat': {}, 'lost': dict(receipts=900),
        'decline': dict(declining=True), 'both': dict(receipts=900, declining=True),
        'high': dict(costly=True, wage=60), 'free': dict(wage=0),
        'failed_transfer': dict(receipts=0),
        **{f'new{n}': dict(new=n) for n in (2,10,20,27,46,49,50)},
    }
    main = {name:closed_form(**spec) for name,spec in specs.items()}
    assert main['flat']['12']['cash'] == 10300
    assert main['lost']['12']['cash'] == 7240
    assert main['free']['12']['cash'] == 16100
    assert main['new46']['12']['cash'] == 89236
    assert main['new46']['minimum_cash'] == 5203
    assert main['new50']['first_unserved'] == 3
    checks = {str(cac): growth_test(cac) for cac in (90,93)}
    return dict(lead_predictions=main, optimistic_cases=countercases(),
                acquisition_cost_sensitivity=checks,
                snapshots={p.name if p.parent == HERE else '../'+p.name:
                           sha256(p.read_bytes()).hexdigest()
                           for p in [HERE/'check.py',HERE/'Plan.md',HERE.parent/'Plan.md']})


if __name__ == '__main__':
    result = calculate()
    (HERE/'Checks.json').write_text(json.dumps(result, indent=2)+'\n', encoding='utf-8')
    print(json.dumps(result, sort_keys=True))
