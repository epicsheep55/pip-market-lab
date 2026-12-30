"""Read-only SOL/USDC history. Run with -B. All output stays beside this file."""
from pathlib import Path
from math import floor, fsum, sqrt
import csv
import io
import json
import sys
import time
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import native as m
from native import S, CH, D, T, U, L, ok

PREFIX = "teams/reversion/"
PERIODS = ("dev", "a", "b", "ab", "dec")
NAME = "Weekly VWAP recapture"
METHOD = ("At 6h UTC intervals, buy a recapture of the prior 7-day SOL-volume VWAP "
          "minus 1.5 weighted standard deviations. A rebound to VWAP must still cover "
          "the stressed costs on a fresh $8 reference ticket. Enter after 5 minutes.")
ASSUMPTIONS = [
    "One long SOL/USDC position, $8 including 0.010 SOL. USDC valued at $1.",
    "Entry outlay at most min($0.82, 10% of equity) including fee and temporary wrap.",
    "Minimum $0.42 principal. Each leg costs 50,000 lamports and 0.10% in primary.",
    "12% stop charged at the bar low before 18% target, 72h timeout.",
    "Stress reduces sale proceeds by another 1%. All results in realized US dollars."
]
LIMITATIONS = [
    "Exchange candles proxy hypothetical fills. No route, wallet, vote or live eligibility is verified.",
    "VWAP dispersion uses five-minute average prices and omits within-candle variation.",
    "The reference ticket is sized at the signal close. Later entry price and balance can differ.",
    "Historical research shares data with other studies. Split and continuous results overlap.",
    "Bootstrap intervals describe sampled exits, with no allowance for multiple experiments."
]


def save(name, data):
    ok(HERE == m.ROOT / "teams" / "reversion", "output path")
    return m.write(PREFIX + name, data)


def fingerprints():
    return m.hashes(["native.py", "spot.py", "tail.py", "Protocol.md", "Native.md",
                     PREFIX + "plan.md", PREFIX + "reversion.py", PREFIX + "test_reversion.py"])


def check_bars(q, lo, hi):
    ok(lo % CH == hi % CH == 0 and hi - lo >= T + S, "bounds")
    for k in range(lo - 7 * D - CH, hi, S):
        if k not in q or q[k][4] <= 0:
            raise ValueError("missing price or turnover at " + m.iso(k))


def moments(q, lo, hi):
    """Use base volume from the same verified files. Retain only six-hour sums."""
    start = lo - 7 * D - CH
    files = ["SOLUSDC-5m-" + mo + ".zip" for mo in m.months(m.iso(start)[:7],
                                                           min("2026-11", m.iso(hi - 1)[:7]))]
    if hi > m.stamp("2026-12-01"):
        files += [f"SOLUSDC-5m-2026-12-{d:02d}.zip" for d in range(1, 25)]
    expected = start
    digest, sums = {}, {}
    for file in files:
        src = m.ROOT / "candles" / file
        data = src.read_bytes()
        digest[file] = m.sha(data)
        ok(src.with_name(file + ".CHECKSUM").read_text("ascii").split() == [digest[file], file],
           "volume checksum")
        unit = 1000 if file.startswith("SOLUSDC-5m-2024") else 1_000_000
        with zipfile.ZipFile(io.BytesIO(data)) as z, z.open(file[:-4] + ".csv") as f:
            for row in csv.reader(io.TextIOWrapper(f, encoding="ascii")):
                k, rem = divmod(int(row[0]), unit)
                if not start <= k < hi:
                    continue
                v, usd = float(row[5]), float(row[7])
                ok(not rem and expected == k and usd == q[k][4] and v > 0, "volume alignment")
                expected += S
                a = sums.setdefault(k - k % CH, [0., 0., 0.])
                a[0] += v
                a[1] += usd
                a[2] += usd * usd / v
    ok(expected == hi, "incomplete volumes")
    return sums, digest


def reference(sums, t):
    end = t - CH
    blocks = [sums[k] for k in range(end - 7 * D, end, CH)]
    v, usd, square = map(fsum, zip(*blocks))
    mean = usd / v
    sd = sqrt(max(0., square / v - mean ** 2))
    return mean, mean - 1.5 * sd


def margin(close, mean):
    fr = m.CASES["stress"]
    cash = floor((8 - .01 * close) * U + 1e-7)
    u, _ = m.affordability(cash, 10_000_000, close, fr.fee)
    if not u:
        return None
    rate = 1 - fr.bps / 10000
    qty = floor(u / U / close * rate * L)
    out = floor(qty / L * mean * rate * (1 - fr.extra / 10000) * U)
    return (out - u) / U - (close + mean) * fr.fee / L


def signal(q, sums, t):
    mean, band = reference(sums, t)
    previous = q[t - CH - S][3]
    close, turnover = q[t - S][3:]
    if turnover < 500 or not previous < band <= close < mean:
        return None
    edge = margin(close, mean)
    if edge is None or edge <= 0:
        return None
    return dict(signal=t, previous=previous, close=close, turnover=turnover,
                vwap=mean, lower_band=band, reference_stress_net=edge)


def run(period):
    lo, hi = m.bounds(period)
    q = m.tape(period)
    check_bars(q, lo, hi)
    sums, files = moments(q, lo, hi)
    signals = [s for t in range(lo, hi - T - S + 1, CH) if (s := signal(q, sums, t))]
    ticks = [x["signal"] for x in signals]
    cases = {name: m.path(q, ticks, lo, hi, fr) for name, fr in m.CASES.items()}
    primary = cases["primary"]
    hold = m.path(q, [lo], lo, hi, m.CASES["primary"], benchmark=True)
    interval = m.ci(primary["trades"], lo, hi)
    details = dict(start=lo, end_exclusive=hi, archives=files, signals=signals, cases=cases,
                   buy_and_hold=hold, interval=interval)
    summary = dict(n=primary["n"], wins=primary["win"], net=primary["net"],
                   stress=cases["stress"]["net"], no_best=primary["no_best"],
                   signals=len(ticks), limits=cases["limits"]["net"], both=cases["both"]["net"],
                   locked=cases["locked"]["net"], reserve=cases["reserve"]["net"],
                   hold=hold["net"], idle=0., vs_idle=primary["vs_idle"], interval=interval,
                   reserve_n=cases["reserve"]["n"], skipped=primary["skipped"])
    return summary, details


def main():
    if sys.argv[1:] == ["freeze"]:
        print(save("freeze.json", dict(files=fingerprints(), created_utc=int(time.time()),
                                       strategies_tested=1, periods=PERIODS, method=METHOD)))
        return
    ok(sys.argv[1:] == ["run"], "use freeze or run")
    seal = m.read(PREFIX + "freeze.json")
    ok(fingerprints() == seal["files"], "frozen source mismatch")
    records, ledger = {}, {}
    for period in PERIODS:
        try:
            records[period], ledger[period] = run(period)
        except (ValueError, KeyError, OSError, zipfile.BadZipFile) as exc:
            records[period] = dict(n=None, wins=None, net=None, stress=None,
                                   no_best=None, unresolved=str(exc))
            ledger[period] = dict(unresolved=str(exc))
        print(period, json.dumps(records[period]), flush=True)
    report = dict(name=NAME, method=METHOD, assumptions=ASSUMPTIONS, limitations=LIMITATIONS,
                  strategies_tested=1, periods=records, units="USD", seed=19,
                  freeze_sha256=m.sha((HERE / "freeze.json").read_bytes()),
                  ledger_sha256=save("ledger.json", ledger))
    print("summary", save("summary.json", report))


if __name__ == "__main__":
    main()
