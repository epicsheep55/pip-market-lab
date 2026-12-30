"""Post-replay reconciliation of PIP-153. Local evidence only."""
from pathlib import Path
from fractions import Fraction
from hashlib import sha256
import json
import sys

BASE = Path(__file__).resolve().parent
OTHER = BASE / "critic"
OLD = BASE.parents[2] / "pip-eight-evidence" / "macro-archive"
PRIMARY = "b243fd2109d660f588b629d6d55adffc9fc470bf5c14dc1ed075ce1df314d024"
REVIEW = "cfdcccd13948e039c8e85678ed0a9eb60092cf749181c4a95f9e5b7c04ad064b"
STOP = "476a125c9106bd156ad300263c51bafbbd050ad1b8fe0c3ab778f43657a18d34"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path, pin=None):
    if pin:
        assert digest(path) == pin, path
    return json.loads(path.read_bytes())


def main():
    a = read(BASE / "Release.json", PRIMARY)
    b = read(OTHER / "Independent.json", REVIEW)
    stops = read(OTHER / "Stops.json", STOP)
    assert stops["parent"] == REVIEW and stops["checker"] == digest(OTHER / "check_stops.py")
    for folder, manifest in [(BASE, a), (OTHER, b)]:
        for name, pin in manifest["files"].items():
            assert digest(folder / name) == pin
    pairs = {"Prices.csv": 1126, "Daily.csv": 4260, "Trades.csv": 30}
    for name, count in pairs.items():
        assert (BASE / name).read_bytes() == (OTHER / name).read_bytes()
        assert len((BASE / name).read_bytes().splitlines()) == count + 1
    method = read(BASE / "Methods.json", a["method"])["code"]
    for name, pin in method["files"].items():
        assert digest(BASE / name) == pin
    seal = read(OTHER / "Seal.json", b["seal"])["spec"]
    assert digest(OTHER / "independent.py") == seal["verifier"]
    assert digest(OTHER / "Scope.md") == seal["scope"]
    inputs = read(BASE / "Inputs.json")
    assert inputs["freeze"] == seal["freeze"] == method["freeze"]
    assert inputs["days"] == inputs["paired_daily"] == b["days"] == 1126
    assert not inputs["hourly_only"] and inputs["hours"] == b["hours"] == 27024
    assert inputs["missing_days"] == b["missing_bars"] == 0
    freeze = read(BASE / "Freeze.json", inputs["freeze"])
    for name, pin in freeze["protocol"].items():
        assert digest(BASE / name) == pin
    assert seal["plan"] == freeze["protocol"]["Plan.md"]
    daily = read(BASE / "Collection.json", inputs["collection"])["daily"]
    hourly = read(OTHER / "Sources.json")
    assert len(inputs["files"]) == len(hourly) == len(daily) == 37
    assert [m["month"] for m in inputs["files"]] == freeze["months"]
    for month in inputs["files"]:
        for label, folder, source in (("daily", BASE / "archive", daily),
                                      ("hourly", OLD, freeze["hourly"])):
            info = month[label]
            z = folder / info["archive"]
            proof = folder / (z.name + ".CHECKSUM")
            assert [digest(z), digest(proof)] == source[month["month"]] == [info["sha256"], info["proof"]]
            assert proof.read_text("ascii").split() == [digest(z), z.name]
            if label == "hourly":
                assert hourly[z.stem] == dict(hours=info["rows"], csv=info["csv_sha256"],
                                               checksum=digest(proof), zip=digest(z))

    report = read(BASE / "Summary.json")
    assert report["cash"] == b["cash_control"] == 8000000 and b["cash_drawdown"] == 0
    def key(r):
        return r["year"], r["case"], r["rule"]
    primary = {key(r): r for r in report["windows"]}
    audit = {key(r): r for r in b["paths"]}
    assert len(primary) == len(audit) == 12 and primary.keys() == audit.keys()
    fields = dict(days="n_days", net_breach="beyond_stop_net", gross="gain_before_friction",
                  best_gain="best_positive", ending="settled", denied="budget_denied",
                  exposed_days="any_position_days", held_at_close_days="held_at_close",
                  below_min_buys="below_minimum_entries", below_min_sales="below_minimum_sales")
    for f in "up down closed wins losses ties net net_without_best missing_exits exits".split():
        fields[f] = f
    ledger = read(BASE / "Ledger.json")
    assert len(ledger) == 30
    for k, p in primary.items():
        q = audit[k]
        own = [t for t in ledger if key(t) == k]
        for f, g in fields.items():
            assert p[f] == q[g], (k, f)
        assert p["buys"] == p["closed"] == len(own)
        assert p["price_breach"] == sum(Fraction(t["exit_px"]) < Fraction(t["entry_px"])*85/100 for t in own)
        assert p["fixed"]*2*p["closed"] == q["fixed"]
        assert p["cost"] == q["fixed"] + q["proportional_and_rounding"] == p["gross"]-p["net"]
        x, y = p["max_drawdown"], q["max_drawdown"]
        for f in ["peak", "trough"]:
            assert x[f] == y[f+"_cash"] and x[f+"_day"] == y[f]
        assert x["recovery"] == y["recovery"]
        assert Fraction(x["trough"]-x["peak"], x["peak"]) == Fraction(y["exact"])
        assert abs(x["signed_percent"] - float(y["percent"])) < 0.00000001
    for year in range(2024, 2027):
        s = audit[year,"standard","sma"]
        h = audit[year,"standard","hold"]
        t = audit[year,"stress","sma"]
        assert report["criteria"][str(year)] == dict(
            hundred=min(s["closed"],t["closed"]) >= 100, beats_cash=s["net"] > 0,
            beats_hold=s["net"] > h["net"], removed_beats_both=s["net_without_best"] > max(h["net"],0),
            stress_positive=t["net"] > 0, complete=s["missing_exits"]+t["missing_exits"] == 0,
            fits_observed_minimum=s["below_minimum_entries"]+s["below_minimum_sales"] == 0)
    matching = {t["exit_date"]:t for t in ledger if t["reason"] == "stop" and t["case"] == "standard"}
    assert matching.keys() == stops["stops"].keys()
    for day, q in stops["stops"].items():
        assert q["spanned"] and not q["first_hour_opened_below"]
        assert Fraction(q["stop"]) == Fraction(matching[day]["exit_px"])
    output = dict(checker=digest(Path(__file__)), primary=PRIMARY, independent=REVIEW,
        hourly_stops=STOP, matching_stop_days=list(matching), matched_rows=pairs,
        paired_months=len(hourly), reconciled_paths=len(primary), criteria_years=list(report["criteria"]))
    data = (json.dumps(output, indent=2, sort_keys=True)+"\n").encode()
    path = BASE / "Comparison.json"
    if not path.exists():
        with path.open("xb") as handle:
            handle.write(data)
    assert path.read_bytes() == data
    print("comparison", digest(path))


if __name__ == "__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("use Python 3.12 -I -B -S")
    main()
