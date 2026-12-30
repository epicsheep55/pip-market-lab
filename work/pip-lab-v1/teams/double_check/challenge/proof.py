"""PIP-203, independent exact checks. No market, wallet or strategy input."""
import hashlib
import json
import sys
from datetime import UTC, datetime
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SCALE = 10**6  # grid for six decimal places in days/months or percentage points
START = F(8)
TARGET = 2 * START
LOT = F(62, 100)
MONTH = F(365, 12)


def digest(name):
    return hashlib.sha256((ROOT / name).read_bytes()).hexdigest()


def write_once(name, body):
    data = (json.dumps(body, sort_keys=True, indent=2) + "\n").encode("ascii")
    path = ROOT / name
    if path.exists():
        assert path.read_bytes() == data, name
    else:
        with path.open("xb") as file:
            file.write(data)
    print(name, digest(name))


def display(n, digits=6):
    """Nonnegative rational, round nearest, ties upward."""
    assert n >= 0
    scale = 10**digits
    units = (2 * n.numerator * scale + n.denominator) // (2 * n.denominator)
    integral, remainder = divmod(units, scale)
    return f"{integral}.{remainder:0{digits}d}"


def up(x):
    return -(-x.numerator // x.denominator)


def log_bounds(x):
    # ln x = 2 * atanh(z). Every omitted positive term has divisor >= 2K + 1.
    z = (x - 1) / (x + 1)
    assert 0 < z < 1
    k = 48
    lo = 2 * sum(z**j / j for j in range(1, 2 * k, 2))
    tail = 2 * z**(2*k+1) / ((2*k+1) * (1-z*z))
    return lo, lo + tail


def certificate(lo, hi):
    assert 0 < hi - lo < F(1, 10**40)
    assert display(lo) == display(hi) and up(lo) == up(hi)
    return display(lo), up(lo)


def fixed_case(gain):
    n = up(START / gain)
    before = START + (n - 1) * gain
    after = before + gain
    assert before < TARGET <= after
    return dict(months=n, previous_dollars=display(before), first_dollars=display(after),
                earned_each_month_dollars=display(gain))


def compound(pct):
    rate = F(pct, 100)
    multiplier = 1 + rate
    l2, h2 = log_bounds(F(2))
    lr, hr = log_bounds(multiplier)
    lo, hi = l2 / hr, h2 / lr
    months, n = certificate(lo, hi)
    days, d = certificate(MONTH * lo, MONTH * hi)
    a, b = 100 + pct, 100
    for k, minimum in [(n - 1, False), (n, True)]:
        assert (a**k >= 2 * b**k) == minimum
    for k, minimum in [(d - 1, False), (d, True)]:
        assert (a**(12*k) >= (2**365) * b**(12*k)) == minimum
    before = START * multiplier**(n-1)
    after = before * multiplier
    assert before < TARGET <= after
    return dict(monthly_percent=pct, equivalent_months=months, equivalent_days=days,
                first_whole_equivalent_day=d, first_monthly_credit=n,
                equivalent_days_at_credit=display(MONTH*n),
                balance_before_credit=display(before, 9), balance_at_credit=display(after, 9),
                fixed_initial_balance=fixed_case(rate*START), fixed_lot=fixed_case(rate*LOT),
                initial_wallet_percent_when_only_lot_earns_rate=display(100*rate*LOT/START),
                lot_percent_for_first_wallet_month=display(100*rate*START/LOT))


def exact_threshold(power, twos):
    # Find adjacent grid points bracketing 100 * (2**(twos/power) - 1).
    def compare(k, factor=1):
        unit = 100 * SCALE * factor
        return (unit+k)**power - (unit**power << twos)
    lo, hi = 0, 200*SCALE
    assert compare(lo) < 0 < compare(hi)
    while hi - lo > 1:
        test = (hi+lo)//2
        if compare(test) < 0:
            lo = test
        else:
            hi = test
    assert compare(lo) < 0 < compare(hi)
    middle = compare(lo+hi, 2)
    assert middle != 0
    closest = lo if middle > 0 else hi
    return dict(lower_fails=display(F(lo, SCALE)),
                upper_suffices=display(F(hi, SCALE)),
                rounded_nearest=display(F(closest, SCALE)),
                exact_exponent_of_two=str(F(twos, power)))


def path(*changes):
    value = START
    levels = [value]
    for p in changes:
        value *= 1 + F(p, 100)
        levels.append(value)
    return levels


def counterexamples():
    recovery = {}
    for loss in (20, 50, 100):
        trough = path(-loss)[-1]
        if trough:
            required = (START - trough)/trough
            assert trough*(1+required) == START
            assert trough*(1+F(loss, 100)) < START
            recovery[str(loss)] = display(100*required)
        else:
            recovery[str(loss)] = "impossible by finite percentage growth on zero"
    flat = path(25, -20)
    reversal = path(100, -50)
    high, low = path(10, 10, 100), path(10, 10, -50)
    assert sum([25, -20]) > 0 and flat[-1] == START
    assert max(reversal) == TARGET and reversal[-1] == START
    assert high[:-1] == low[:-1] and max(low) < TARGET < high[-1] and low[-1] < START
    prior = F(1580, 100)
    cash = prior - LOT
    outcomes = [cash + F(amount, 100) for amount in (60, 90)]
    assert outcomes[0] < TARGET < outcomes[1]
    near = TARGET - F(1, 10**6)
    assert near < TARGET and display(near, 2) == display(TARGET, 2)
    return dict(required_recovery_percent_by_loss_percent=recovery,
                plus25_minus20=list(map(display, flat)),
                plus100_minus50=list(map(display, reversal)),
                incomplete_possible_high=list(map(display, high)),
                incomplete_possible_low=list(map(display, low)),
                unpriced_prior_settled_dollars=display(prior),
                unpriced_cash_after_debit=display(cash),
                unpriced_minimum_net_receipt=display(TARGET - cash),
                unpriced_possible_endings=list(map(display, outcomes)),
                cent_rounded_false_positive=display(near))


def main():
    if not __debug__ or not sys.dont_write_bytecode or sys.version_info[:2] != (3, 12):
        raise SystemExit("Requires Python 3.12 -B with assertions enabled")
    inputs = {name: digest(name) for name in ("Design.md", "proof.py")}
    action, = sys.argv[1:]
    seal_path = ROOT / "Seal.json"
    if action == "seal" and not seal_path.exists():
        assert not (ROOT / "Proof.json").exists()
        write_once("Seal.json", dict(inputs=inputs, python=sys.version.split()[0],
                    sealed_utc=datetime.now(UTC).isoformat(timespec="seconds")))
        return
    seal = json.loads(seal_path.read_bytes())
    assert seal["inputs"] == inputs and seal["python"] == sys.version.split()[0]
    if action == "seal":
        print("Verified existing seal", digest("Seal.json"))
        return
    assert action in ("run", "receipt", "verify")
    proof = dict(seal=digest("Seal.json"), wallet_months=[compound(i) for i in (1, 2, 5)],
                 target_days=[dict(days=d, daily_percent=exact_threshold(d, 1),
                              equivalent_monthly_percent=exact_threshold(12*d, 365))
                              for d in (30, 90, 365)],
                 synthetic_dollars=counterexamples())
    if action != "run":
        assert (ROOT / "Proof.json").exists()
    write_once("Proof.json", proof)
    if action in ("receipt", "verify"):
        if action == "verify":
            assert (ROOT / "Receipt.json").exists()
        write_once("Receipt.json", {key: digest(key) for key in
                    (*inputs, "Seal.json", "Proof.json", "Review.md")})


if __name__ == "__main__":
    main()
