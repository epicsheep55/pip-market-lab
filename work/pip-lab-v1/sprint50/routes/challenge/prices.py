"""Independent integer witness for the synthetic 50 cent fixed Order study."""
from hashlib import sha256
import json
from math import gcd
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
P = 500000
NOMINAL = (9772, 10000, 10001, 1000000, 9007199254740997)
RATES = (1000000, 997563)
SALES = range(470000, 531001)
SOURCES = {
    "sprint50/routes/Plan.md": "54f932954704ef1af9a8452ee6aeaed7f235b6d44f02c7276fc0fb186f6e792c",
    "sprint50/routes/Precision.md": "de1694bf3da6f9d4a9d321091456cce12561494a28c273444feac38c0aa762cb",
    "live33/fixed/operator/trial02/live/admission.py": "c6e65e06425a792cb4315f7a3ccafe2fad88067b3f2ded445ea864de45ec59ea",
}


def need(ok, name):
    if not ok:
        raise ValueError(name)


def minimum(n):
    return n - (74 * n) // 10000


def continuous(n, g, e, h):
    # Pairwise comparisons of the two lower and two upper requirements.
    return (97 * n <= 103 * g and 97 * e <= 103 * h and
            9409 * P <= 10000 * h and 10000 * n * e <= 10609 * P * g)


def test(n, g, e, h, a, p, radius=0):
    # a and p in micro-USD. Radius is measured in half a micro-dollar.
    lo, hi = 2 * p - radius, 2 * p + radius
    return (995000 <= a <= 1005000 and lo > 0,
            194 * P * a <= 100 * g * lo,
            100 * n * hi <= 206 * P * a,
            97 * g * hi <= 200 * h * a,
            200 * e * a <= 103 * g * lo)


def witness(n, g, e, h, a, radius):
    # Find the first integer mark meeting both monotone lower requirements.
    p = max(1, -(-(194 * P * a + 100 * g * radius) // (200 * g)),
            -(-(200 * e * a + 103 * g * radius) // (206 * g)))
    if all(test(n, g, e, h, a, p, radius)):
        return p
    return None


def segment(values):
    if not values:
        return dict(first=None, last=None, count=0)
    need(len(values) == values[-1] - values[0] + 1, "noncontiguous acceptance")
    return dict(first=values[0], last=values[-1], count=len(values))


def sweep(n):
    g = minimum(n)
    greatest, remainder = divmod(10609 * P * g, 10000 * n)
    smallest = ((9409 * P // 10000 - 1) * 10000) // 9926 + 1
    history = []
    records = {a: [[], []] for a in RATES}
    for e in SALES:
        h = minimum(e)
        possible = continuous(n, g, e, h)
        need(possible == (smallest <= e <= greatest), "continuous endpoints")
        if possible:
            history.append(e)
        for a, levels in records.items():
            for radius in (0, 1):
                p = witness(n, g, e, h, a, radius)
                if p is not None:
                    need(possible and not all(test(n, g, e, h, a, p - 1, radius)), "minimal mark")
                    need(not radius or levels[0][-1] == e, "half-unit inclusion")
                    levels[radius].append(e)
    need(history[0] == smallest and history[-1] == greatest, "bounds")
    return dict(nominal=n, guaranteed=g, continuous=segment(history),
                upper_product_slack=remainder, upper_plus_one_shortfall=10000 * n - remainder,
                marks={str(a): dict(exact=segment(levels[0]), full_band=segment(levels[1]))
                       for a, levels in records.items()})


def diagnose(n, e, a, p):
    if p is None or a is None:
        return "unknown"
    names = ("invalid_rate_or_mark", "buy_minimum", "buy_nominal", "sale_minimum", "sale_nominal")
    return next((tag for tag, ok in zip(names, test(n, minimum(n), e, minimum(e), a, p), strict=True)
                 if not ok), "compatible")


def boundary(low, high):
    n, g = 1000000, 992600
    need(high == 526524 and minimum(low) == 470450, "frozen limits")
    need(gcd(485000, 992600) == 200 and 485000 // 200 == 2425 and 992600 // 200 == 4963
         and gcd(4963, 10) == gcd(4963, 2425) == 1, "finite decimal proof")
    successful = []
    for a in range(995000, 1005001):
        p = (2425 * a) // 4963
        matches = [x for x in (p, p + 1) if all(test(n, g, low, 470450, a, x))]
        need(bool(matches) == (a % 4963 == 0), "rate cancellation")
        need(witness(n, g, low, 470450, a, 1) is None, "singleton cannot contain a band")
        if matches:
            successful.append([a, matches[0]])
    need(successful == [[997563, 487425], [1002526, 489850]], "compatible six-place rates")
    floor = (2425 * 1000000) // 4963
    rows = []
    for a, p in [(1000000, floor), (1000000, floor + 1), (997563, 487424),
                 (997563, 487425), (997563, 487426), (997563, None), (None, 487425)]:
        rows.append(dict(rate=a, mark=p, status=diagnose(n, low, a, p)))
    need([row["status"] for row in rows] == ["buy_minimum", "sale_minimum", "buy_minimum",
         "compatible", "sale_minimum", "unknown", "unknown"], "singleton decisions")
    limits = []
    for a in (994999, 995000, 1005000, 1005001):
        p = a // 2
        checks = test(n, g, 500000, minimum(500000), a, p)
        need(all(checks[1:]) and checks[0] == (a in (995000, 1005000)), "conversion range")
        limits.append(dict(rate=a, mark=p, status=diagnose(n, 500000, a, p)))
    extrema = []
    for a in RATES:
        for e in (low - 1, low, low + 1, high - 1, high, high + 1):
            h = minimum(e)
            extrema.append(dict(rate=a, sale_nominal=e, sale_minimum=h, continuous=continuous(n, g, e, h),
                                first_exact_mark=witness(n, g, e, h, a, 0),
                                first_full_band_mark=witness(n, g, e, h, a, 1)))
    return dict(six_place_rates_checked=10001, exact_rate_mark_pairs=successful,
                lower_singleton=rows, rate_limits=limits, edge_cases=extrema)


def run():
    need(sys.version_info[:2] == (3, 12), "Python 3.12")
    for path, pin in SOURCES.items():
        need(sha256((LAB / path).read_bytes()).hexdigest() == pin, path)
    sweeps = [sweep(n) for n in NOMINAL]
    base = sweeps[3]["continuous"]
    summary = {"continuous": sum(s["continuous"]["count"] for s in sweeps)}
    for a in RATES:
        summary[str(a)] = {k: sum(s["marks"][str(a)][k]["count"] for s in sweeps)
                           for k in ("exact", "full_band")}
    return dict(synthetic_only=True, unique_nominal_pairs=len(SALES) * len(NOMINAL),
                summary=summary, sweeps=sweeps, boundary=boundary(base["first"], base["last"]),
                declared_sources=SOURCES, script_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                plan_sha256=sha256((HERE / "PrecisionPlan.md").read_bytes()).hexdigest(),
                new_prices=0, verified_sales=0, stage_credit=0, live_authority=False)


if __name__ == "__main__":
    result = run()
    data = (json.dumps(result, ensure_ascii=True, sort_keys=True, indent=2) + "\n").encode("ascii")
    if sys.argv[1:] == ["check"]:
        need(data == (HERE / "Prices.json").read_bytes(), "receipt mismatch")
        print(result["summary"])
    elif not sys.argv[1:]:
        sys.stdout.buffer.write(data)
    else:
        raise SystemExit("Use no arguments or check")
