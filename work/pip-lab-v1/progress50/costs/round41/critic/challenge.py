"""PIP-370 integer witness checks. No price files or other modules are loaded."""
from decimal import Decimal


def challenge(price, rule, extra, r):
    """Check exact candidate witnesses, then independently take each largest lot."""
    # One tick * one whole step = tn*sn / den dollars. Neither the starting
    # price nor either gross value is rounded to cents or to a quote increment.
    pn, pd = price.as_integer_ratio()
    tn, td = rule["tick"].as_integer_ratio()
    sn, sd = rule["step"].as_integer_ratio()
    ticks = -(-(pn * td * 1001) // (pd * tn * 1000))
    den = td * sd
    gross = ticks * tn * sn
    stressed = (ticks * 85 * 999 // 100_000) * tn * sn
    assert gross > 0 and extra in (0, 200)
    b, bd = rule["minimum"].as_integer_ratio()
    B, Bd = rule["maximum"].as_integer_ratio()
    q, qd = rule["quote_min"].as_integer_ratio()
    Q, Qd = rule["quote_max"].as_integer_ratio()
    m, md = rule["min_funds"].as_integer_ratio()

    def legal(n):
        if (n <= 0 or n * sn * bd < b * sd or n * sn * Bd > B * sd
                or n * gross * 100 < 42 * den):
            return False
        for value in (n * gross, n * stressed):
            if (value <= 0 or value * md < m * den or value * qd < q * den
                    or value * Qd > Q * den):
                return False
        return True

    # In millionths of a dollar, one lot costs gross * 1,001,000 / den.
    scaled_cost = gross * 1_001_000

    def affordable(cents):
        available = (10_000 * cents - extra) * den
        lots, remainder = divmod(available, scaled_cost)
        assert 0 <= remainder < scaled_cost
        return lots

    n = r["n"]
    if n is None:
        # Instead of constructing the minimum, disprove it at the maximum
        # permitted by *all* upper bounds. Lower bounds are monotone up to it.
        most = min(B * sd // (Bd * sn), Q * den // (Qd * gross))
        if stressed:
            most = min(most, Q * den // (Qd * stressed))
        assert not legal(most), "a permitted lot exists"
        assert r["gross"] is r["minimum"] is r["first_cent"] is None, "spurious cost"
        checks = 2
    else:
        assert type(n) is int and legal(n), "minimum violates a bound"
        assert not legal(n - 1), "previous step is eligible"
        num, scale = r["gross"].as_integer_ratio()
        assert num * den == scale * n * gross, "gross principal"
        num, scale = r["minimum"].as_integer_ratio()
        assert num * den * 1_000_000 == scale * (n * scaled_cost + extra * den), "all-in minimum"
        cent = r["first_cent"]
        # Existence under a budget is distinct from applying the largest-lot
        # policy. A larger affordable lot can breach an upper limit.
        assert type(cent) is int and cent > 0 and affordable(cent) >= n, "rounded cap too small"
        assert affordable(cent - 1) < n, "earlier cent sufficient"
        checks = 6
    for cents in (62, 80, 82):
        lots = affordable(cents)
        assert r[f"fit{cents}"] is legal(lots), ("largest-lot verdict", cents, lots)
        checks += 1
    return checks


def tests():
    """Count distinct synthetic witnesses and intentionally incorrect claims."""
    d = Decimal
    rule = dict(minimum=d(1), maximum=d(100), step=d(1), tick=d(".00001"),
                min_funds=d(".0001"), quote_min=d(".0001"), quote_max=d(10),
                quote_step=d(1))

    def row(n, gross, minimum, cent, a, b, c):
        return dict(n=n, gross=d(gross) if gross else None, minimum=d(minimum) if minimum else None,
                    first_cent=cent, fit62=a, fit80=b, fit82=c)

    impossible = row(None, None, None, None, False, False, False)
    two = row(2, ".6006", ".6012006", 61, True, True, True)
    upper = row(3, ".6006", ".6012006", 61, True, True, False)
    examples = [
        # Exactly 42 cents invested, and equality at the stressed quote minimum.
        (".41958", {"quote_min": d(".35664")}, 0, row(1, ".42", ".42042", 43, True, True, True)),
        (".30", {"min_funds": d(".50998")}, 0, two),
        (".30", {"min_funds": d(".509981")}, 0, row(3, ".9009", ".9018009", 91, False, False, False)),
        (".30", {"min_funds": d(".509981"), "maximum": d(2)}, 0, impossible),
        (".10", {"tick": d(1), "minimum": d(".5"), "step": d(".5")}, 0, impossible),
        # 4 lots cost .8016008. At 82 cents a fourth lot displaces 3 and
        # breaks either upper limit independently. At 80 cents 3 still fit.
        (".20", {"maximum": d(3)}, 0, upper),
        (".20", {"quote_max": d(".6006")}, 0, upper),
        (".6187", {}, 0, row(1, ".61932", ".61993932", 62, True, True, True)),
        (".6187", {}, 200, row(1, ".61932", ".62013932", 63, False, True, True)),
        # Exact whole cent requires no extra cent. Above 82 is still finite.
        ("9.99", {"tick": d(".01")}, 0, row(1, "10", "10.01", 1001, False, False, False)),
        # The first whole-cent budget covers 420 units of .01, but the policy
        # chooses 429 steps and breaches the upper bound even at that budget.
        (".10", {"step": d(".01"), "minimum": d("4.2"), "maximum": d("4.2")}, 0,
         row(420, ".42042", ".42084042", 43, False, False, False)),
    ]
    for price, changes, fee, record in examples:
        assert challenge(d(price), rule | changes, fee, record) == (5 if record["n"] is None else 9)
    assert d(".001002001") * 429 <= d(".43") < d(".001002001") * 430
    false_claims = [impossible, two | {"first_cent": 60}, two | {"first_cent": 62},
                    two | {"gross": d(".60")}, two | {"minimum": d(".6006")},
                    two | {"fit82": False}, row(3, ".9009", ".9018009", 91, True, True, True)]
    for record in false_claims:
        try:
            challenge(d(".30"), rule, 0, record)
        except AssertionError:
            continue
        raise AssertionError(("False claim accepted", record))
    return len(examples) + len(false_claims)
