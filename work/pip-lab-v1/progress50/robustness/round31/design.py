"""Pre-specified PIP-344 schedule designs. The rank generator cannot see gains."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from random import Random
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent / "round25"))
from stress import PROOF, decode, pinned, require, source

SCOPE = "9f86f75f4f7db876adb860d18729987944b7413d2783f9c1488f92633f0119d4"
PRICES = "9b59f2594d601525fcf53face2855a880f8b5b3f823ca1fdea61daff40dcfd42"
PEER = "705053a7a98842c46a4532e211da7062e65015ad9686dd2d83cb8294236ebb59"
CASES = tuple(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))
DESIGNS = ("count", "ordered")
OWNERS = ("drawdown", "critic", "breadth", "extension", "omit_jump", "median_day",
          "peer_drop", "concentration", "horizons")
SAMPLES = 8192
LIMIT = 65536


def guard():
    require(__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.dont_write_bytecode and sys.flags.no_site, "Python 3.12 -B -I -S required")


def functions():
    return {owner: run_path(str(HERE / owner / "module.py")) for owner in OWNERS}


def case(row):
    return row["window"], row.get("feed", row.get("signal")), row["micro"]


def inputs():
    pinned(HERE / "Scope.md", SCOPE)
    price = json.loads(pinned(HERE.parent / "round29/Prices.json", PRICES))
    prior = ROOT / "ideas/round29"
    receipt = json.loads(pinned(prior / "Agreement.json", PEER))
    require(price["table"] == receipt["opportunities"] and not receipt["passed"], "input mismatch")
    appointments = decode(pinned(HERE.parent / "round29/Opportunities.csv", price["table"]))
    require(Counter(r["status"] for r in appointments) == price["statuses"], "eligibility mismatch")
    accounts, sales = [decode(pinned(prior / filename, receipt["files"][filename]))
                       for filename in ("Accounts.csv", "Sales.csv")]
    _, _, (base, daily, _) = source()
    controls = {case(r): r for r in base if r["signal"] == r["execution"] and r["mode"] == "daily"}
    original = [r for r in daily if r["signal"] == r["execution"] and r["mode"] == "daily"]
    measures = {case(r): r for r in accounts}
    require(set(controls) == set(measures) == set(CASES) and len(accounts) == 8, "incomplete account")
    pool, chosen, unfiltered = {}, {}, {}
    for k in CASES:
        w, feed, fee = k
        low = "2025-08-01T00:00Z" if w == "full" else "2026-08-01T00:00Z"
        pool[k] = [r for r in appointments if r["status"] == "ok" and r["decision"] >= low
                   and r["feed"] == feed and r["micro"] == fee]
        chosen[k] = [r for r in sales if case(r) == k]
        unfiltered[k] = [r for r in original if case(r) == k]
        require(len(chosen[k]) == (97 if w == "full" else 14), "actual count changed")
        require(len(unfiltered[k]) == int(controls[k]["sales"]), "missing control trade")
        require(measures[k]["passive"] == controls[k]["passive"] and
                measures[k]["control"] == controls[k]["cash"], "control mismatch")
    return pool, chosen, unfiltered, measures, (appointments, accounts, sales)


def seed(k, design):
    require(k in CASES and design in DESIGNS, "unexpected design")
    return "|".join(("PIP-344", *k, design))


def ranks(size, label):
    require(type(size) is int and size > 0, "invalid support")
    if size <= SAMPLES:
        yield from range(size)
    else:
        rng = Random(label)
        for _ in range(LIMIT):
            yield rng.randrange(size)


def sample(schedules, label, evaluate):
    paths, gains = [], []
    digest, attempts, examples = sha256(), 0, []
    exhaustive = schedules.total <= SAMPLES
    for rank in ranks(schedules.total, label):
        path = schedules.unrank(rank)
        attempts += 1
        if attempts in (1, 2, 10, 100, 1000, SAMPLES):
            examples.append((rank, path))
        gain = evaluate(path)
        digest.update(f"{rank}|{gain}\n".encode("ascii"))
        if gain is not None:
            require(type(gain) is int, "imprecise funding")
            paths.append(path)
            gains.append(gain)
            if not exhaustive and len(paths) == SAMPLES:
                break
    require(paths and (exhaustive or len(paths) == SAMPLES), "withhold short simulation")
    details = dict(seed=label, exhaustive=exhaustive, draws=len(paths), attempts=attempts,
                   excluded=attempts - len(paths), stream_sha256=digest.hexdigest())
    return paths, gains, details, examples


def manifest():
    guard()
    pool, chosen, _, _, _ = inputs()
    loader = run_path(str(HERE / "drawdown/module.py"))
    schedule = {}
    for k, design in product(CASES, DESIGNS):
        model = loader["build"](pool[k], chosen[k], design)
        schedule[seed(k, design)] = dict(eligible=len(pool[k]), purchases=len(chosen[k]),
                                         compatible=model.total, exhaustive=model.total <= SAMPLES)
    files = ("design.py", "drawdown/module.py", "omit_jump/module.py", "median_day/module.py")
    return dict(scope=SCOPE, source=PROOF, peer=PEER, pricing=PRICES, draws=SAMPLES, limit=LIMIT,
                files={name: sha256((HERE / name).read_bytes()).hexdigest() for name in files},
                designs=schedule)


if __name__ == "__main__":
    guard()
    require(sys.argv[1:] == ["freeze"], "expected freeze")
    payload = (json.dumps(manifest(), sort_keys=True, indent=2) + "\n").encode()
    with (HERE / "Freeze.json").open("xb") as f:
        f.write(payload)
    print(sha256(payload).hexdigest())
