"""Conditional execution-price differences on already funded decisions only."""
import csv
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "round25"))
from stress import PROOF, ROOT, decode, pinned, require, source

FEEDS = ("kucoin", "binance")
CELLS = tuple(product(("full", "restart"), FEEDS, ("daily", "continuation"), ("0", "200")))
OWNERS = ("breadth", "extension", "drawdown", "peer_drop", "median_day", "omit_jump",
          "concentration", "horizons", "critic")
ZERO = D(0)


def key(row):
    return tuple(row[name] for name in ("window", "signal", "mode", "micro"))


def index(rows):
    books = {(c, f): {} for c in CELLS for f in FEEDS}
    for row in rows:
        case, feed, t = key(row), row["execution"], row["decision"]
        require((case, feed) in books, "unrecognized account")
        book = books[case, feed]
        require(t and t not in book and row["symbol"], "duplicate or empty purchase")
        book[t] = row
    return {c: tuple(books[c, f] for f in FEEDS) for c in CELLS}


def diagnostic(k, b):
    """Per-sale lower net and mutually exclusive sources of execution differences."""
    common = sorted(k.keys() & b.keys())
    require(common, "no common purchases")
    high_k = high_b = loss = price = strict_floor = ZERO
    strict = 0
    events, one_sided = [], []
    for d in common:
        x, y = k[d], b[d]
        require(x["decision"] == y["decision"] == d and x["entry"] == y["entry"]
                and x["symbol"] == y["symbol"], "incomparable purchases")
        a, z = D(x["net"]), D(y["net"])
        require(a.is_finite() and z.is_finite(), "nonfinite result")
        same = (x["exit"] == y["exit"] and x["reason"] == y["reason"]
                and D(x["units"]) == D(y["units"]))
        if same:
            strict += 1
            price += z - a
            strict_floor += min(a, z)
        high_k += a
        high_b += z
        loss += abs(z - a)
        if (a > 0) != (z > 0):
            events.append(dict(decision=d, symbol=x["symbol"], strict=same,
                               kucoin=str(a), binance=str(z)))
    # min(a,b) = (a+b-|a-b|)/2 avoids picking a feed for an account.
    floor = (high_k + high_b - loss) / 2
    require(floor <= min(high_k, high_b), "invalid lower bound")
    alone = {}
    for feed, book, other in (("kucoin", k, b), ("binance", b, k)):
        alone[feed] = ZERO
        for d in sorted(book.keys() - other.keys()):
            net = D(book[d]["net"])
            require(net.is_finite(), "unpriced singleton")
            alone[feed] += net
            one_sided.append(dict(decision=d, symbol=book[d]["symbol"], feed=feed, net=str(net)))
    delta = high_b - high_k
    singleton = alone["binance"] - alone["kucoin"]
    weaker = min(high_k + alone["kucoin"], high_b + alone["binance"])
    out = dict(paired=len(common), strict=strict, kucoin_net=str(high_k), binance_net=str(high_b),
               floor=str(floor), strict_floor=str(strict_floor), price_delta=str(price),
               changed_delta=str(delta - price), delta=str(delta), unilateral_delta=str(singleton),
               total_delta=str(delta + singleton), lower_complete_net=str(weaker),
               paired_floor_above_weaker_account=floor > weaker,
               kucoin_extra=str(high_k - floor), binance_extra=str(high_b - floor),
               reversals=events, unpaired=one_sided)
    for feed in FEEDS:
        out[feed + "_unpaired"] = str(alone[feed])
        out[feed + "_sole_gain"] = str(sum((max(ZERO, D(r[feed])) for r in events), ZERO))
    return out


def cross_checks(c, evidence, result, attribution):
    w, signal, mode, micro = c
    tag = "|".join(c)
    coverage, reviews, months, coins, quotes, changed, critic = (
        evidence[n][tag] for n in (*OWNERS[:6], "critic"))
    fee = evidence["concentration"]["|".join(c[:3])]
    require(result["paired"] == coverage["paired"] == months["paired"] == coins["common"]
            == reviews["paired"] == critic["paired"] == fee["paired" + micro], "coverage mismatch")
    require(coverage["singletons"] == len(result["unpaired"]), "one-sided records")
    for f in FEEDS:
        require(coverage[f + "_only"] == sum(reviews[f + "_only"].values()), "unexplained skip")
    require(result["strict"] == quotes["strict"] == critic["strict"]
            and result["paired"] == result["strict"] + changed["changed"], "lot attribution")
    require(D(result["floor"]) == D(months["net"]) == D(coins["floor"])
            == D(critic["floor"]) == D(fee["lower" + micro]), "lower bound mismatch")
    require(D(result["strict_floor"]) == D(quotes["floor"])
            and D(result["delta"]) == D(critic["delta"]), "paired arithmetic")
    require(all(D(coins[k]) == D(critic[k]) for k in ("no_asset", "no_best")), "concentration")
    require(D(result["price_delta"]) == D(quotes["delta"])
            and D(result["changed_delta"]) == D(changed["delta"]), "attribution")
    anchor = attribution[w, mode, micro]
    field = "execution_first" if signal == "kucoin" else "execution_second"
    require(D(result["total_delta"]) == D(anchor[field]), "existing account gap mismatch")
    for f in FEEDS:
        net = D(result[f + "_net"]) + D(result[f + "_unpaired"])
        require(net == D(anchor[signal[0] + f[0]]) - 8, "underlying account mismatch")
    line = dict(window=w, signal=signal, mode=mode, micro=micro, paired=result["paired"],
                paired_days=coverage["paired_entry_days"], strict=result["strict"],
                one_sided=coverage["singletons"])
    for name in ("price_delta", "changed_delta", "unilateral_delta", "total_delta",
                 "kucoin_net", "binance_net", "kucoin_sole_gain", "binance_sole_gain", "floor",
                 "lower_complete_net"):
        line[name] = result[name]
    line.update(top=coins["top"], no_asset=coins["no_asset"], no_best=coins["no_best"])
    return line


def load_module(owner):
    require(owner in OWNERS, "unknown owner")
    return run_path(str(HERE / owner / "module.py"))


def check():
    proof, receipt, (accounts, sales, reviews) = source()
    anchor = decode(pinned(ROOT / "evidence/round21/Attribution.csv", proof["attribution"]))
    benchmarks = {(r["window"], r["mode"], r["micro"]): r for r in anchor}
    require(len(benchmarks) == len(anchor) == 8, "missing original attributions")
    cases = index(sales)
    evidence = {}
    for owner in OWNERS:
        fn = load_module(owner)
        if owner == "critic":
            data = fn["independent"](accounts, sales)
        elif owner == "extension":
            data = fn["analyze"](cases, accounts, reviews)
        else:
            data = fn["analyze"](cases)
        evidence[owner] = data
    rows, comparisons = [], {}
    for c, pair in cases.items():
        result = diagnostic(*pair)
        comparisons["|".join(c)] = result
        rows.append(cross_checks(c, evidence, result, benchmarks))
    paired = sum(r["paired"] for r in rows)
    singles = sum(r["one_sided"] for r in rows)
    reuse = evidence["horizons"]
    require(2 * paired + singles == len(sales) and paired == reuse["all_cells"]["occurrences"]
            and not reuse["independent_evidence"], "repeated rows or coverage mismatch")
    require(sum(r["matched_reviews"] for r in evidence["extension"].values()) * 2 == len(reviews),
            "review coverage")
    for p in reuse["comparisons"]:
        cell = "|".join(("restart", p["signal"], p["mode"], p["micro"]))
        require(D(p["restart_lower"]) == D(comparisons[cell]["floor"]), "restart total")
    findings = dict(paired_floor_above_weaker_account=sum(
        r["paired_floor_above_weaker_account"] for r in comparisons.values()))
    for window in ("full", "restart"):
        subset = [r for r in rows if r["window"] == window]
        findings[window] = {"cases": len(subset), **{
            field + "_positive": sum(D(r[field]) > 0 for r in subset)
            for field in ("floor", "no_asset", "no_best")}}
    return rows, dict(agreement=PROOF, attribution=proof["attribution"], files=receipt["files"],
                      difference="Binance minus KuCoin with one fixed nomination source",
                      scope="Recorded net dollars on shared purchases. Unpaired effects separate.",
                      new_observations=0, executable=False, cases=comparisons,
                      diagnostics=evidence, findings=findings)


def publish(rows, result, record=False):
    f = StringIO(newline="")
    writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    assets = {"Comparison.csv": f.getvalue(), "Evidence.json": json.dumps(
        result, sort_keys=True, indent=2, allow_nan=False) + "\n"}
    if record:
        require(not any((HERE / name).exists() for name in assets), "preserve prior results")
    for name, text in assets.items():
        payload = text.encode("utf-8")
        if record:
            with (HERE / name).open("xb") as f:
                f.write(payload)
        require((HERE / name).read_bytes() == payload, "report mismatch " + name)
        print(name, sha256(payload).hexdigest())
    print(result["findings"])


if __name__ == "__main__":
    require(__debug__ and sys.version_info[:2] == (3, 12) and sys.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site, "use Python 3.12 -B -I -S")
    require(sys.argv[1:] in (["record"], ["verify"]), "expected record or verify")
    publish(*check(), record=sys.argv[1] == "record")
