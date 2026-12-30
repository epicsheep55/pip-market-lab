"""One peer-breadth trial using unchanged daily prices, controls and settlement."""
from collections import Counter
from decimal import Decimal as D
from hashlib import file_digest
from itertools import product
from pathlib import Path
import json
import runpy
import sys

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
        and sys.flags.isolated and sys.flags.no_site):
    raise RuntimeError("Use Python 3.12 -B -I -S")
HOME = Path(__file__).resolve().parent
TEAM = HOME.parent
ROOT = HOME.parents[2]
SOURCE = ROOT / "source"
OLD = ROOT / "ideas/round25"
PRIOR = ROOT / "ideas/round27"
BASE = PRIOR / "retest"
CHOICES = TEAM / "breadth/Choices.csv"
LOTS = ROOT / "robustness/round29/Opportunities.csv"
FEEDS = ("kucoin", "binance")
PINS = {
    TEAM / "Plan.md": "92dce3cc484c2dadc4308678e4507efdf8886ffa15b6cd36b5daec591cf833fa",
    CHOICES: "b5246c877e0a2dac549d5828252ebc3b4168c93197122397fc66b1ea2ce92165",
    LOTS: "058810009ddc34bb5390eafcdfae873d9b79ba578a3566567a8ccb5b1f22f03e",
    LOTS.parent / "Prices.json": "9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42",
    BASE / "primary.py": "85ad60d5e9e01985119d7cda92f91e0a603784f2fe227dd9cf2fa9c65d6c2181",
    BASE / "daycache.py": "c117f6fa76b022b6aa96272b1a9bd712607e6fe06b209935796517608de16cb5",
    BASE / "Receipt.json": "08b529779a71bcbb505f4a45e3bc4e58c47421992354b7ba15ee2b497075e797",
    OLD / "Agreement.json": "06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9",
    PRIOR / "Agreement.json": "c8e21b3714da34eccfcc7e5788d2e81622e9d60bfa4c807c17596834bdff6dba",
    SOURCE / "Receipt.json": "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    SOURCE / "costs.py": "96ab04fb305a6a9e2889271acafbe25ceca13dfa20f12a98c9547971d6eb316f",
}


def digest(path):
    assert path == path.resolve() and path.is_relative_to(ROOT)
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def checked_code():
    for name in ("primary.py", "daycache.py"):
        assert digest(BASE / name) == PINS[BASE / name]
    daily = runpy.run_path(str(BASE / "primary.py"))
    assert Path(sys.modules["daycache"].__file__) == BASE / "daycache.py"
    return daily


def frozen(contract, lot_pin):
    assert digest(TEAM / "Freeze.json") == contract
    assert digest(LOTS) == lot_pin
    for file, pin in PINS.items():
        assert digest(file) == pin, file.name
    paths = (HOME / "primary.py", HOME / "test.py", TEAM / "Freeze.json", TEAM / "Plan.md",
             TEAM / "breadth/Receipt.json", LOTS.parent / "opportunities.py",
             SOURCE / "pick.py", ROOT / "continuation/day.py", ROOT / "continuation/fixed.py",
             ROOT / "timing/prices.py", ROOT / "timing/slots.py", ROOT / "score.py",
             ROOT / "common.py", *PINS)
    return {path.relative_to(ROOT).as_posix():digest(path) for path in paths}


def schedules(calendar, approved, originals, tickers):
    by_feed = {feed:{} for feed in FEEDS}
    for instant, stamp, row, source in zip(*calendar, approved, originals, strict=True):
        assert stamp == row["decision"] == source["decision"]
        for feed in FEEDS:
            assert source[feed] in ("", *tickers)
            assert row[feed] in ("", source[feed]), (feed, stamp, "substitution")
            assert instant not in by_feed[feed]
            by_feed[feed][instant] = row[feed]
    return by_feed


def inputs(c, rows):
    assert c.v.H == 3600 and c.DAY == 86400 and c.TICKET == D(".62")
    assert c.TIMES == {"full": c.v.epoch("2025-08-01"), "restart": c.v.epoch("2026-08-01")}
    assert c.U == c.v.epoch("2026-12-01") and c.TERMS == (0, 200)
    assert set(c.SOURCES2) == set(FEEDS)
    assert c.data(SOURCE / "Receipt.json")["inputs"] == digest(SOURCE / "Cost-inputs.json")
    for rel, pin in c.data(SOURCE / "Cost-inputs.json").items():
        assert digest(ROOT / rel) == pin, rel
    for folder, doc in ((SOURCE, "Receipt.json"), (OLD, "Agreement.json"), (PRIOR, "Agreement.json")):
        pins = c.data(folder / doc)["files"]
        for name in ("Accounts.csv", "Sales.csv", "Reviews.csv"):
            assert digest(folder / name) == pins[name], (folder.name, name)
    prior = c.data(BASE / "Receipt.json")
    assert prior["files"] == c.data(PRIOR / "Agreement.json")["files"]
    assert not prior["problems"] and digest(BASE / "New.csv") == prior["new_hash"]
    assert digest(SOURCE / "Picks.csv") == c.data(SOURCE / "Choices.json")["files"]["Picks.csv"]
    clocks = range(c.L, c.U, 6*c.H)
    assert len(clocks) == 1948 and clocks[-488] == c.TIMES["restart"]
    selected = schedules((clocks, map(c.v.iso, clocks)), rows(CHOICES), rows(SOURCE / "Picks.csv"), c.v.TICKERS)
    controls = {}
    for r in rows(SOURCE / "Accounts.csv"):
        if r["mode"] != "daily" or r["signal"] != r["execution"]:
            continue
        key = r["window"], r["execution"], int(r["micro"])
        assert key not in controls and not int(r["missing"]) and not int(r["unresolved"])
        controls[key] = D(r["cash"]), D(r["passive"])
    cases = list(product(c.TIMES, FEEDS, c.TERMS))
    assert len(cases) == 8 and set(controls) == set(cases)
    return selected, controls, cases


def merge_checked(cache, extra):
    duplicate = 0
    for key, (status, rec, _) in extra.items():
        if key in cache:
            assert cache[key][:2] == (status, rec), ("conflicting day price", key)
            duplicate += 1
        else:
            cache[key] = (status, rec, "round27")
    return duplicate


def stock(c, daily, rules):
    days = daily["Days"](c, rules)
    days.ledger(SOURCE, "source")
    days.ledger(OLD, "round25")
    assert len(days.cache) == 2514 and days.counts["source_extensions_excluded"] == 578
    earlier = daily["Days"](c, rules)
    earlier.ledger(PRIOR, "round27")
    assert len(earlier.cache) == 1880
    keys = {}
    for row in daily["rows"](BASE / "New.csv"):
        lot = (row["feed"], int(row["micro"]), row["decision"], row["symbol"])
        assert D(row["cap"]) == c.TICKET and lot not in keys and row["status"] == "close"
        keys[lot] = (row["status"], None)
        assert earlier.cache[lot][:2] == keys[lot]
    assert len(keys) == 2
    checked = len(days.cache.keys() | earlier.cache.keys())
    assert checked == 2516
    days.older()
    assert keys.keys().isdisjoint(days.cache)
    n = merge_checked(days.cache, earlier.cache)
    days.counts["round27_duplicate"] = n
    days.counts["round27_unique"] = len(earlier.cache)-n
    assert days.counts["round27_unique"] == 2
    return days, checked


def offered(c, rows, rules, days):
    provenance = c.data(LOTS.parent / "Prices.json")
    assert provenance["table"] == digest(LOTS) and D(provenance["cap"]) == c.TICKET
    assert not provenance["missing"] and not provenance["unresolved"]
    assert provenance["program"] == digest(LOTS.parent / "opportunities.py")
    eligible = {(feed, fee, row["decision"], row[feed])
                for row in rows(SOURCE / "Picks.csv") if c.v.epoch(row["decision"])+25*c.H<c.U
                for feed in FEEDS if row[feed] for fee in c.TERMS}
    assert len(eligible) == provenance["size"] == 3560
    origins = {}
    seen = Counter()
    for r in rows(LOTS):
        key = r["feed"], int(r["micro"]), r["decision"], r["symbol"]
        assert key in eligible and key not in origins, key
        status = r["status"]
        assert status in ("ok", "close", "open")
        if status == "ok":
            rec = c.norm(r)
            sys.modules["daycache"].validate(c, rec, key, c.TICKET, rules[key[3]])
        else:
            assert not any(r[f] for f in c.SOLD)
            rec = None
        if key in days.cache:
            assert days.cache[key][:2] == (status, rec), ("shared ledger mismatch", key)
            seen["matched"] += 1
            if days.cache[key][2] != "archive":
                seen["source_25_27"] += 1
        else:
            days.cache[key] = (status, rec, "opportunity")
            seen["added"] += 1
        origins[key] = r["origin"]
        seen[status] += 1
    assert origins.keys() == eligible, ("missing opportunities", len(eligible - origins.keys()))
    assert seen["source_25_27"] == 2426
    assert Counter(origins.values()) == provenance["origin"]
    assert all(seen[k] == n for k,n in provenance["statuses"].items())
    return origins, seen


class Verified:
    """Read only released prices. Flag smaller caps for separate review."""
    def __init__(self, c, days, origins):
        self.c = c
        self.days = days
        self.origins = origins
        self.uses = Counter()
        self.source = Counter()
        self.flags = []

    def lookup(self, info, cash, book):
        c = self.c
        assert book is None
        cap = c.v.terms(cash)
        lot = tuple(info[k] for k in ("feed", "micro", "decision", "symbol"))
        if cap != c.TICKET or lot not in self.origins or lot not in self.days.cache:
            reason = "lower_cap" if cap != c.TICKET else "absent_price"
            self.flags.append(dict(**info, cap=cap, status=reason, **dict.fromkeys(c.SOLD, "")))
            self.uses["withheld"] += 1
            raise c.Absent(c.v.epoch(lot[2]), reason)
        status, rec, used = self.days.cache[lot]
        self.uses[used] += 1
        self.source[self.origins[lot]] += 1
        return status, rec, used


def run(c, daily):
    rows = daily["rows"]
    selected, controls, cases = inputs(c, rows)
    rules_path = ROOT.parent / "teams/quantity_hold/Rules.json"
    assert c.hashed(rules_path) == "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e"
    rules = {s:c.v.Rule(**{k:D(v) for k,v in values.items()})
             for s,values in c.data(rules_path).items()}
    assert tuple(rules) == tuple(c.v.TICKERS)
    days, checked = stock(c, daily, rules)
    before = len(days.cache)
    origins, coverage = offered(c, rows, rules, days)
    pricing = Verified(c, days, origins)
    output = {"Accounts": [], "Reviews": [], "Sales": []}
    tests, problems = {}, []
    for key in cases:
        row, reviews, sales, error = daily["replay"](
            c, key, selected[key[1]], controls[key], pricing, None)
        output["Accounts"].append(row)
        output["Reviews"].extend(reviews)
        output["Sales"].extend(sales)
        if error:
            problems.append(error)
        checks = dict(complete=not error, cash=not error and row["cash"]>8,
                      passive=not error and row["cash"]>row["passive"],
                      control=not error and row["cash"]>row["control"])
        if key[0] == "full":
            checks.update(sales=len(sales)>=100, no_best=not error and row["no_best"]>8,
                          no_asset=not error and row["no_asset"]>8)
        tests["|".join(map(str,key))] = checks
    assert len(output["Accounts"])==8 and (problems or len(output["Reviews"])==9744)
    assert len(output["Sales"]) == sum(r["sales"] for r in output["Accounts"])
    assert pricing.uses.total() == sum(bool(r["used"]) for r in output["Reviews"])
    assert not pricing.uses["computed"] and len(pricing.flags)==len(problems)
    receipt = dict(freeze=digest(HOME / "Freeze.json"), parent=digest(TEAM / "Freeze.json"),
                   plan=digest(TEAM / "Plan.md"), schedule=digest(CHOICES), opportunities=digest(LOTS),
                   controls=8, reused_controls=True, checked=checked, prior_keys=before,
                   archive=days.counts, coverage=coverage, pricing=pricing.uses,
                   shared_origins=pricing.source, new_keys=0, flagged=len(pricing.flags),
                   problems=problems, sizes={k:len(v) for k,v in output.items()},
                   gates=tests, numerical_pass=all(all(a.values()) for a in tests.values()))
    return output, pricing.flags, receipt


def guard(event, args):
    if event == "open" and isinstance(args[0], (str,bytes)):
        name = str(args[0]).replace("\\","/").lower()
        if any(fragment in name for fragment in ("/inputs/", "/venue_public/", "/later_archive/")):
            raise RuntimeError("Raw prices excluded")


def main():
    op, contract, lot_pin = sys.argv[1:]
    assert op in ("seal", "save")
    sys.addaudithook(guard)
    pin = HOME / "Freeze.json"
    method = (json.dumps(frozen(contract,lot_pin),sort_keys=True,indent=2)+"\n").encode("ascii")
    if op == "seal":
        with pin.open("xb") as stream:
            stream.write(method)
        print(digest(pin))
        return
    assert method == pin.read_bytes()
    for f in ("Accounts.csv","Reviews.csv","Sales.csv","New.csv","Flags.csv","Receipt.json"):
        assert not (HOME / f).exists(), f
    for rel, expected in json.loads((TEAM / "Freeze.json").read_bytes())["inputs"].items():
        assert digest(ROOT / rel) == expected, rel
    daily = checked_code()
    sys.path.insert(0, str(SOURCE))
    import costs as c
    assert Path(c.__file__) == SOURCE / "costs.py"
    output, flags, receipt = run(c, daily)
    lead = "window,feed,micro,decision,symbol,"
    empty_sales = (lead + ",".join(c.SOLD) + ",settled,cap\n").encode()
    empty_new = (lead + "cap,status," + ",".join(c.SOLD) + "\n").encode()
    files = {}
    for table, records in output.items():
        assert records or table=="Sales"
        name = table+".csv"
        files[name] = c.keep(HOME / name, c.table(records) if records else empty_sales, True)
    receipt["files"] = files
    receipt["new_hash"] = c.keep(HOME / "New.csv", empty_new, True)
    if flags:
        receipt["flags_hash"] = c.keep(HOME / "Flags.csv", c.table(flags), True)
    print(c.keep(HOME / "Receipt.json", c.pack(receipt), True))
    print(receipt["sizes"], receipt["pricing"], receipt["coverage"], receipt["problems"])


if __name__ == "__main__":
    main()
