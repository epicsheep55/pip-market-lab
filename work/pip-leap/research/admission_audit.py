"""Read only the seven archived public reviews. Print arithmetic checks and synthetic controls."""
from decimal import Decimal as D, ROUND_CEILING, ROUND_FLOOR, getcontext
from pathlib import Path
from fractions import Fraction
import csv
import json

getcontext().prec = 48
ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / 'outputs' / 'Pip-Market-Replay' / 'Reviews.csv'
TOL = D('1e-12')  # absolute tolerance in percentage points
MICRO = 10**6
RATE = 10**4

def integer(x):
    assert x == x.to_integral_value()
    return int(x)

def pct(delta, base):
    return 100 * delta / base

def candidates(s, n, f, recovery):
    # Conditional model. Treat all three archival money fields as exact numeric amounts.
    # The numeric screen is also used as the USD reference in the recovery test.
    # No external rates enter the calculation. 1 micro-unit times .0001 USD is 1e-10 USD.
    gross, target = [integer(x * MICRO * RATE) for x in (n+f, s+f)]
    matches = []
    for k in range(5000, 15001):  # assumed FX grid .5000 through 1.5000 inclusive
        if gross % k:
            continue
        units = gross // k
        required = (target+k-1)//k
        implied_pct = D(100)*(required-units)/units
        if abs(recovery - implied_pct) <= TOL:
            matches.append((k, units, required))
    return matches

def ratio_check(s,n,f,recovery):
    # Independent check with no discrete FX grid. The .5 to 1.5 bound remains a model assumption.
    # Gross USD <1 implies U <= 2,000,000 micros. Distinct reduced fractions under this
    # denominator bound differ by >=1/M**2, which exceeds twice the ratio error allowance.
    assert 0 < n+f < 1
    M = 2*MICRO
    tol = Fraction(TOL)/100
    assert Fraction(1, M*M) > 2*tol
    gross = Fraction(n+f)*MICRO
    target = Fraction(s+f)*MICRO
    observed = 1+Fraction(recovery)/100
    ratio = observed.limit_denominator(M)
    assert abs(ratio-observed) <= tol
    a,b = ratio.numerator,ratio.denominator
    results = []
    for j in range(1,M//b+1):
        u,t = j*b,j*a
        rate = gross/u
        if Fraction(1,2) <= rate <= Fraction(3,2) and (t-1)*rate < target <= t*rate:
            results.append((u,t,rate))
    return results

def audit(row):
    s,n,f,r,g,recovery = (D(row[col]) for col in (
        'screen_usdc','immediate_net_usd','round_trip_network_usd',
        'resized_usdc','gap_pct','gross_recovery_pct'))
    gap = pct(s-n,s)
    continuous = pct(s-n,n+f)
    assert abs(g-gap) <= TOL
    assert abs(recovery-continuous) > TOL
    possible = candidates(s,n,f,recovery)
    assert len(possible)==1, possible
    k, units, required = possible[0]
    fx = D(k)/RATE
    assert ratio_check(s,n,f,recovery) == [(units,required,Fraction(fx))]
    assert D(units)*fx/MICRO-f == n
    assert D(required-1)*fx/MICRO < s+f <= D(required)*fx/MICRO
    assert abs(D(100)*(required-units)/units-recovery) <= TOL
    floor = int((s*MICRO/fx).to_integral_value(rounding=ROUND_FLOOR))
    ceiling = int((s*MICRO/fx).to_integral_value(rounding=ROUND_CEILING))
    final_units = integer(r*MICRO)
    return dict(asset=row['asset'],cycle=row['cycle'],utc=row['utc'],
        screen=str(s),resized=str(r),resized_minus_screen_micros=final_units-integer(s*MICRO),
        immediate_net_usd=str(n),network_usd=str(f),screen_gap_pct=row['gap_pct'],
        reported_recovery_pct=row['gross_recovery_pct'],
        continuous_recovery_pct=f'{continuous:.12f}',
        conditional_fit=dict(fx_usd_per_usdc=f'{fx:.4f}',gross_return_micros=units,
            break_even_micros=required,minimum_target_surplus_usd=str(D(required)*fx/MICRO-(s+f)),
            screen_number_divided_by_fx_floor_micros=floor,
            screen_number_divided_by_fx_ceil_micros=ceiling,
            resized_relation='floor' if final_units==floor else 'ceil' if final_units==ceiling else 'neither'),
        one_new_account=row['one_new_account'],two_new_accounts=row['two_new_accounts'])

def examples():
    # Synthetic route functions. All percentage cutoffs in these checks are illustrative.
    x,n,f = D('.82'), D('.78804112'), D('.0062')
    z = D('.723662')
    scaled = n*z/x
    fixed = (n+f)*z/x-f
    assert abs(scaled-fixed-f*(1-z/x)) < D('1e-45')
    linear = n/2
    curved = x/2-(x-n)/4
    half_fixed = (n+f)/2-f
    assert half_fixed < D('.96')*x/2 <= linear < D('.97')*x/2 < curved
    # At fixed .0062, an assumed gap ceiling of 4% switches near the resized amount.
    threshold = D('.04')
    xstar = f/(threshold-1+(n+f)/x)
    assert D('.72') < xstar < z
    def gap_at(a):
        return 100*(1-(n+f)/x+f/a)
    assert gap_at(D('.72'))>4>gap_at(z)
    # Distinct accounting for refundable deposits, currency valuation and paid fees.
    assert D('.814') + D('.0001')*59 <= x < D('.814') + D('.0001')*61
    assert x*D('.998') < x < x*D('1.002')
    assert D('.82')-D('.70')-D('.12') < D('.05')
    assert D('.69')+D('.12') == D('.81')
    return dict(half_size='.41',linear_net=str(linear),curved_net=str(curved),
        proportional_gross_less_fixed=str(half_fixed),resized_size=str(z),
        resized_proportional_net=f'{scaled:.12f}',resized_less_fixed=f'{fixed:.12f}',
        constant_fee_gap_pct_at_resized=f'{gap_at(z):.12f}',
        constant_fee_gap_pct_at_rounded_size_0_72=f'{gap_at(D(".72")):.12f}',
        four_pct_hypothetical_boundary=f'{xstar:.12f}')

with SOURCE.open(encoding='utf-8-sig', newline='') as f:
    rows = [audit(r) for r in csv.DictReader(f)]
assert [r['cycle'] for r in rows] == ['6728','6898','7003','7090','7386','7436','7701']
assert all(r['resized_minus_screen_micros'] != 0 for r in rows)
assert sum(r['screen']=='0.82' for r in rows)==1
assert all(r['one_new_account']=='fresh size required' for r in rows)
assert sum(r['two_new_accounts']=='opening stop' for r in rows)==6
print(json.dumps(dict(source='outputs/Pip-Market-Replay/Reviews.csv',
    interpretation='Conditional arithmetic only. No archived raw quotes, verified FX feed, size rule or execution inferred.',
    model='Exact archive decimals. Six-decimal USDC, one rate per row in [0.5000,1.5000] by 0.0001. Ceiling break-even target. Recovery tolerance 1e-12 percentage points.',
    cross_check='Independent rational reconstruction without rate steps, still conditional on exact fields, six decimals, upward rounding, the same rate bound and error tolerance.',
    rows=rows,synthetic=examples()),indent=2))
