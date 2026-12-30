"""Offline historical audit of the frozen R1 scorers. No service or wallet imports."""
import calendar
from collections import Counter
import csv, hashlib, io, json, math, re, sys, types, zipfile
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
WORK = ROOT.parent
ORIGIN = WORK / "pip-leap" / "architecture" / "origins"
MOOD = ROOT / "teams" / "mood"
ENGINE = ROOT / "engine"
OUT = HERE / "results"
PINS = {
    ROOT / "protocol.json": "a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0",
    HERE / "Plan.md": "9a2c7adb925c509a3c90ffe36a06f4ea237f97d13318beb6f95798211f9a9d4c",
    ORIGIN.parent / "Origins.md": "764986463609031f142dc520e8558ebab27ed0442f0999f01482a55adf91443f",
    ORIGIN / "manifest.json": "f911a342c1bc4223c2e1ffe045d2511e5836e8d8ff79536ffc2beaa17d9b2651",
    ORIGIN / "History-coverage.csv": "97c4c5ba49c4b4c5d85b8b6dc10b275d80aec34b1e113ef9d8ab99c4f9a070b6",
    MOOD / "alternative-me-fng.json": "ed24e872f51887dfff302648fb2f477b8d08767c299e235f5847c8631e45e8ed",
}
SYMS = tuple(s + "USDT" for s in "BCH BNB BTC EOS ETH LTC XRP".split())
MONTHS = [f"{2020+i//12}-{i%12+1:02d}" for i in range(50)]
BTC = SYMS.index("BTCUSDT")
HOUR, DAY, WARM = 3600, 86400, 224
NUM = re.compile(r"[0-9]+(?:\.[0-9]+)?")


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def digest(path):
    check(path.resolve() == path and path.is_file(), f"input path {path}")
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def pinned():
    for path, pin in PINS.items():
        check(digest(path) == pin, f"changed {path.name}")
    plan = json.loads((ROOT / "protocol.json").read_bytes())["data"]
    for name in ("sim.py", "tape.py", "eco.py", "features.py", "rules.py", "race.py"):
        check(digest(ENGINE / name) == plan["rules"][name], "changed R1 " + name)
    check(digest(ROOT / "Study.md") == plan["spec"], "changed study")
    check(digest(MOOD / "daily.csv") == plan["mood"], "changed R1 daily sentiment")
    return plan


PLAN = pinned()
sys.path.insert(0, str(ENGINE))
import features
import rules
import sim
import tape

for mod in (features, rules, sim, tape):
    check(Path(mod.__file__).resolve() == ENGINE / (mod.__name__ + ".py"), "module identity")
check(list(rules.LABELS) == PLAN["arms"] and list(rules.HOLD) == PLAN["hours"], "labels")
check([list(case) for case in sim.CASES] == PLAN["scenarios"] and sim.START == PLAN["start"], "cases")
CASES = sim.CASES[:2]


def sentiment():
    src = json.loads((MOOD / "source.json").read_bytes())
    raw = json.loads((MOOD / "alternative-me-fng.json").read_bytes())
    check(src["raw_sha256"] == PINS[MOOD / "alternative-me-fng.json"], "source link")
    check(raw["name"] == "Fear and Greed Index" and raw["metadata"]["error"] is None, "sentiment header")
    result = {}
    for d in raw["data"]:
        t, value = int(d["timestamp"]), int(d["value"])
        check(t % DAY == 0 and t not in result and 0 <= value <= 100, "sentiment date or value")
        result[t] = value
    check(len(result) == src["raw_rows"] == 3248, "raw dates")
    recent = features.moodseries((MOOD / "daily.csv").read_bytes())
    lo, hi = min(recent), max(recent)
    check(recent == {t:v for t,v in result.items() if lo <= t <= hi}, "R1 mood mismatch")
    return result


def read_archive(entry, log, holes):
    sym, ym, fn = entry["symbol"], entry["month"], entry["file"]
    check(fn == f"{sym}-1h-{ym}.zip" and sym in SYMS and ym in MONTHS[:-1], "file identity")
    paths = [ORIGIN / "quarantine" / fn, ORIGIN / "archive" / fn]
    if sym == "BTCUSDT":
        paths.append(WORK / "pip-eight-evidence" / "macro-archive" / fn)
    matches = [p for p in paths if p.is_file()]
    check(len(matches) == 1, "missing or ambiguous " + fn)
    path = matches[0]
    ck = path.with_suffix(".zip.CHECKSUM")
    check(200 <= path.stat().st_size <= 250000 and ck.stat().st_size <= 256, "archive size")
    pin = digest(path)
    check(pin == entry["sha256"] and ck.read_text("ascii").split() == [pin, fn], "source checksum")
    start = tape.ts(ym)
    n = calendar.monthrange(*map(int, ym.split("-")))[1] * 24
    check(n == entry["hours"], "month length")
    result = bytearray(n * tape.ST.size)
    reasons = {}
    invalid, inactive = [], []
    prev = -1
    with zipfile.ZipFile(path) as z:
        check(z.namelist() == [fn[:-4] + ".csv"] and z.infolist()[0].file_size <= 350000, "member")
        with z.open(z.namelist()[0]) as raw:
            for line in raw:
                r = line.decode("ascii").rstrip("\r\n").split(",")
                check(len(r) == 12 and all(len(a) <= 40 and NUM.fullmatch(a) for a in r), "schema")
                t, rest = divmod(int(r[0]), 1000)
                i, residual = divmod(t - start, HOUR)
                check(rest == residual == 0 and prev < i < n, "ordering or time")
                for k in range(prev + 1, i):
                    reasons[k] = "absent"
                prev = i
                if int(r[6]) != (t + HOUR) * 1000 - 1:
                    reasons[i] = "invalid_close_time"
                    invalid.append([int(r[0]), int(r[6])])
                    continue
                o,h,lo,c,vol,q,buybase,buyq = [Decimal(r[k]) for k in (1,2,3,4,5,7,9,10)]
                count = int(r[8])
                if not (0 < lo <= min(o,c) <= max(o,c) <= h and 0 <= buybase <= vol and 0 <= buyq <= q):
                    reasons[i] = "invalid_price_or_volume"
                    continue
                if min(vol, q, count) <= 0:
                    inactive.append(t)
                    reasons[i] = "inactive"
                    continue
                if not lo * vol * Decimal(".999") <= q <= h * vol * Decimal("1.001"):
                    reasons[i] = "invalid_quote_range"
                    continue
                tape.ST.pack_into(result, i*tape.ST.size, float(o), float(h), float(lo),
                                  float(c), float(q), count, float(buyq))
    for k in range(prev + 1, n):
        reasons[k] = "absent"
    check(invalid == entry.get("invalid_intervals_ms", []) and inactive == entry["inactive"], "gap identity")
    check(n - len(reasons) == entry["bars"], "valid bars do not match manifest")
    for i, why in reasons.items():
        holes.append(dict(symbol=sym, t=start+i*HOUR, utc=tape.iso(start+i*HOUR), reason=why))
    log.append(dict(path=path.relative_to(WORK).as_posix(), archive_sha256=pin, checksum_sha256=digest(ck),
                    valid=n-len(reasons), invalid=len(invalid), inactive=len(inactive),
                    absent=sum(v=="absent" for v in reasons.values())))
    return result


class Month:
    """Compact copy of precisely 224 warmup hours and the current calendar month."""
    syms = SYMS

    def __init__(self, left, right, previous, current):
        self.start = tape.ts(left) - WARM*HOUR
        self.n = (tape.ts(right)-self.start)//HOUR
        self.data = b"".join(previous[j][-WARM*tape.ST.size:] + current[j] for j in range(7))
        check(len(self.data) == self.n*7*tape.ST.size, "month bytes")

    def col(self, j, i, k):
        return tape.Tape.col(self, j, i, k)


def coverage(x, left, right):
    missing = Counter()
    gaps = set()
    for j, sym in enumerate(SYMS):
        for i in range(x.n):
            if x.col(j,i,0) <= 0:
                missing[sym[:-4]] += 1
                gaps.add(i)
    return dict(month=left, begin=tape.iso(tape.ts(left)), end_exclusive=tape.iso(tape.ts(right)),
                covered=not gaps, hours=x.n-WARM, missing_warmup_hours=sum(i < WARM for i in gaps),
                missing_test_hours=sum(i >= WARM for i in gaps), asset_hours_missing=sum(missing.values()),
                by_asset=",".join(f"{s}={n}" for s,n in missing.items()))


def bitcoin(x, a, b, bp, fee):
    p, q = x.col(BTC,a+1,0), x.col(BTC,b-1,0)
    return sim.cost(sim.LIMIT,q/p,bp,fee) if min(p,q)>0 else None


# Run the exact R1 function in an isolated namespace with only its benchmark callback changed.
# The shared function, code, and globals are never modified.
part = types.FunctionType(sim.part.__code__, dict(sim.part.__globals__, buyhold=bitcoin))
check(part.__code__ is sim.part.__code__ and sim.buyhold is not bitcoin, "benchmark isolation")


def signal_grid(x, mood, audit):
    grid = {(arm,1): [] for arm in range(1,13)}
    grid[8,2] = []
    for i in range(WARM,x.n,6):
        t = x.start + i*HOUR
        v = [features.feature(x,j,i) for j in range(7)]
        check(t % (6*HOUR) == 0 and all(f is not None for f in v), "review time or features")
        days = [(t//DAY-lag)*DAY for lag in (1,2)]
        values = [mood.get(d) for d in days]
        audit.append(dict(decision=t, last_completed_open=t-HOUR, prior_utc=days[0],
                          prior_score=values[0], lag2_utc=days[1], lag2_score=values[1]))
        for (arm,lag), picks in grid.items():
            picks.append((i, rules.pick(arm,v,SYMS,values[lag-1])))
    return grid


def run_path(x, grid, left, right, arm, lag, case):
    phase = "earlier" if left < "2022-02" else "later"
    r = part(x,"legacy",arm,grid[arm,lag],left,right,phase,case)
    r["hold_btc"] = r.pop("hold_sol")
    gross_btc = bitcoin(x,WARM,x.n,0,0)
    p, q = x.col(BTC,WARM+1,0), x.col(BTC,x.n-1,0)
    r.update(mood_lag_days=lag, hold_btc_gross=gross_btc, btc_entry=p, btc_exit=q,
             regime="up" if q>p else "down" if q<p else "flat", hold_cash=0)
    # Recompute gross P&L on the same trades before rounding their logged price ratios.
    gross = []
    for decision, symbol, entry, exit_t, why, size, ratio, pnl, settled in r["trades"]:
        i = (decision - x.start)//HOUR
        reason,k,factor = sim.outcome(x,SYMS.index(symbol),i,rules.HOLD[arm-1])
        check((reason,x.start + k*HOUR,round(factor,12)) == (why,exit_t,ratio), "trade identity")
        check(entry == decision+HOUR and tape.ts(left) <= decision <= exit_t < tape.ts(right), "window")
        check(sim.cost(size,factor,*case[1:]) == pnl, "cashflow")
        gross.append(sim.cost(size,factor,0,0))
    fixed = 2*case[2]*r["n"]
    costs = sum(gross) - r["closed_net"]
    check(costs >= fixed and abs(r["cost_total"] - costs) <= r["n"], "charge amount")
    r.update(gross_ledger=gross, gross_closed=sum(gross), gross_wins=sum(p>0 for p in gross),
             fixed_cost=fixed, variable_cost=costs-fixed, exact_cost=costs,
             activity="none" if not r["n"] else "1-3" if r["n"]<4 else "4+")
    return r


def csv_bytes(rows):
    f = io.StringIO(newline="")
    w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    return f.getvalue().encode("ascii")


def store(name, payload):
    return tape.write(OUT / name, payload)


def main():
    OUT.mkdir(exist_ok=True)
    manifest = json.loads((ORIGIN/"manifest.json").read_bytes())
    arch = {(r["symbol"], r["month"]):r for r in manifest}
    expected = list(csv.DictReader((ORIGIN/"History-coverage.csv").read_text("ascii").splitlines()))
    check(len(arch)==len(manifest)==343 and len(expected)==49, "frozen inventory")
    check(expected[0]["month"]=="continuous" and expected[0]["covered"]=="False", "continuous failure")
    mood = sentiment()
    log, holes, covered, audit = [], [], [], []
    ledgers = {1:bytearray(),2:bytearray()}
    previous = None
    for index,left in enumerate(MONTHS[:-1]):
        current = [read_archive(arch[sym,left],log,holes) for sym in SYMS]
        if previous is not None:
            right = MONTHS[index+1]
            x = Month(left,right,previous,current)
            c = coverage(x,left,right)
            check({k:str(v) for k,v in c.items()}==expected[index], f"coverage discrepancy {left}")
            covered.append(c)
            if c["covered"]:
                grid = signal_grid(x,mood,audit)
                for arm,lag in grid:
                    for case in CASES:
                        r = run_path(x,grid,left,right,arm,lag,case)
                        ledgers[lag].extend(tape.canon(r))
        previous = current
    n = sum(c["covered"] for c in covered)
    check(n==28 and len(covered)==48, "monthly population")
    check(ledgers[1].count(b"\n")==n*24 and ledgers[2].count(b"\n")==n*2, "arm count")
    origin_rows = [r for r in holes if tape.ts("2020-02")+DAY <= r["t"] < tape.ts("2024-02")]
    check(len(origin_rows)==int(expected[0]["asset_hours_missing"]) and
          len(set(r["t"] for r in origin_rows))==int(expected[0]["missing_test_hours"]), "source outage count")
    rawfiles = {"monthly.jsonl": bytes(ledgers[1]), "lag2.jsonl": bytes(ledgers[2]),
                "sources.csv": csv_bytes(log), "coverage.csv": csv_bytes(covered),
                "outages.csv":csv_bytes(holes), "sentiment.csv":csv_bytes(audit)}
    receipt = dict(
        frozen={p.relative_to(WORK).as_posix():h for p,h in PINS.items()},
        engine=PLAN["rules"], mood_recent=PLAN["mood"], code=digest(HERE/"legacy.py"),
        sources=len(log), valid_bars=sum(r["valid"] for r in log), outages=dict(Counter(r["reason"] for r in holes)),
        months=len(covered), eligible=n, minimum_descriptive=36, continuous=False, live=False,
        decisions_per_arm=len(audit), prior_day_missing=sum(r["prior_score"] is None for r in audit),
        two_days_missing=sum(r["lag2_score"] is None for r in audit),
        outputs={name: store(name,payload) for name,payload in rawfiles.items()})
    print("Receipt",store("receipt.json",tape.canon(receipt)),flush=True)


if __name__ == "__main__":
    main()
