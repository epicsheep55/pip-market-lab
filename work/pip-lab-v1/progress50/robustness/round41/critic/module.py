"""PIP-372. Independently rebuild phase comparisons from the pinned nomination and terms files."""
from collections import Counter, defaultdict
import csv
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

BASE = Path(__file__).resolve().parents[3] / "ideas" / "round39"
PIN = "dcc8f6604db197470b5f695e4029b87be5bd11a195aea0c2f15b890cabc0721b"
FIRST = datetime(2025, 8, 1, tzinfo=UTC)
RESTART = datetime(2026, 8, 1, tzinfo=UTC)
END = datetime(2026, 12, 1, tzinfo=UTC)
H = timedelta(hours=1)
COINS = set("BNB BTC ETH SOL TAO XRP ZEC".split())
PHASES = ("00","06","12","18")
FEEDS = ("kucoin","binance")
MICROS = ("0","200")
SCALE = 10**12
# Every equal peer weighting from one through six divides 60.
UNIT = 60 * SCALE


def require(ok, why):
    if not ok:
        raise ValueError(why)


def inputs():
    raw = (BASE / "Agreement.json").read_bytes()
    require(sha256(raw).hexdigest() == PIN, "Changed PIP-365 agreement")
    agreement = json.loads(raw)
    require(set(agreement["files"]) == {"Summary.csv","Decisions.csv","Terms.csv"}, "Manifest")
    for name, pin in agreement["files"].items():
        with (BASE / name).open("rb") as src:
            require(sha256_digest(src) == pin, name)
    return agreement


def sha256_digest(src):
    h = sha256()
    for block in iter(lambda: src.read(65536), b""):
        h.update(block)
    return h.hexdigest()


def amount(text):
    x = Decimal(text)
    require(x.is_finite(), "Missing monetary term")
    a, b = x.as_integer_ratio()
    scaled, remainder = divmod(a*SCALE, b)
    require(not remainder, "Unexpected precision")
    return scaled


def index_key(row):
    return row["feed"], row["micro"], row["decision"]


def decision_time(text):
    t = datetime.fromisoformat(text)
    require(FIRST <= t and t+25*H < END and t.hour % 6 == 0
            and t.strftime("%Y-%m-%dT%H:00Z") == text and t.minute == 0, "Clock or alignment")
    return t


def payment(row, d):
    status = row["status"]
    if status != "ok":
        require(status in ("close","open") and not any(row[k] for k in
                ("entry","exit","units","buy","sell","debit","credit","net")), "Incomplete term")
        return None
    entry = datetime.fromisoformat(row["entry"])
    sale = datetime.fromisoformat(row["exit"])
    require(entry == d + H and sale.minute == sale.second == sale.microsecond == 0, "Entry or exit clock")
    if row["reason"] == "time":
        require(sale == d + 25*H, "Wrong daily expiry")
        end = sale
    else:
        require(row["reason"] == "stop" and entry <= sale < d + 25*H, "Invalid stop")
        end = sale + H
    units,buy,sell,debit,credit = (amount(row[k]) for k in ("units","buy","sell","debit","credit"))
    fixed = int(row["micro"]) * 10**6
    require(min(units,buy,sell,debit,credit) > 0 and debit <= 62*SCALE//100
            and units*buy >= 42*SCALE*SCALE//100, "Invalid purchase")
    require(units*buy*1001 == (debit-fixed)*1000*SCALE, "Debit arithmetic")
    require(units*sell*999 == (credit+fixed)*1000*SCALE, "Credit arithmetic")
    net = credit-debit
    require(net == amount(row["net"]), "Net mismatch")
    return net, end


def contrast(nominee, terms):
    require(terms.keys() == COINS and nominee in COINS, "Incomplete symbols")
    if terms[nominee] is None:
        return None
    other = [v[0] for s,v in terms.items() if s != nominee and v is not None]
    if not other:
        return None
    pick = terms[nominee][0] * 60
    peer = sum(other) * (60 // len(other))
    last = max(v[1] for v in terms.values() if v is not None)
    return pick, peer, last


def records(agreement):
    nominations, buckets, types = {}, {}, Counter()
    by_choice = {}
    with (BASE/"Decisions.csv").open(encoding="ascii", newline="") as src:
        for row in csv.DictReader(src, strict=True):
            key = feed, micro, text = index_key(row)
            d = decision_time(text)
            require(feed in FEEDS and micro in MICROS and key not in nominations, "Duplicate decision")
            require(row["restart"] == str(int(d >= RESTART)) and row["missing"] == row["unresolved"] == "0",
                    "Incomplete nomination or restart mismatch")
            require(row["symbol"] in COINS and
                    by_choice.setdefault((feed,d),row["symbol"]) == row["symbol"], "Changed nomination")
            nominations[key] = d, row["symbol"], row["status"], row["category"]
            buckets[key] = {}
    with (BASE/"Terms.csv").open(encoding="ascii", newline="") as src:
        for row in csv.DictReader(src, strict=True):
            key, symbol = index_key(row), row["symbol"]
            require(key in buckets and symbol in COINS and symbol not in buckets[key], "Unexpected term")
            terms = buckets[key]
            terms[symbol] = payment(row, nominations[key][0])
            types[row["status"]] += 1
            if symbol == nominations[key][1]:
                require(row["status"] == nominations[key][2], "Nominee status mismatch")
    verified = agreement["verified"]
    require(len(nominations) == verified["decisions"] == len(by_choice)*2 and
            len(by_choice) == verified["nominations"] and sum(types.values()) == verified["terms"]
            and types == agreement["types"], "Coverage mismatch")
    result = []
    for key, (d, symbol, status, category) in nominations.items():
        item = contrast(symbol, buckets[key])
        require((item is not None) == (category == "matched"), "Comparison eligibility")
        if item is not None:
            result.append((key[0],key[1],d,symbol,*item))
    require(len(result) == verified["matched_comparisons"], "Matched count")
    return result


def summarize(samples, split_days=False):
    require(samples, "Empty phase")
    previous = None
    touches = picked = peer = wins = cash_wins = 0
    for d, last, a, b in sorted(samples):
        entry = d + H
        if previous is not None:
            require(entry >= previous and (not split_days or entry > previous), "Overlapping intervals")
            touches += entry == previous
        previous = last
        picked += a
        peer += b
        wins += a > b
        cash_wins += a > 0
    n = len(samples)
    return dict(n=n, picked=str(Fraction(picked,n*UNIT)), peer=str(Fraction(peer,n*UNIT)),
                diff=str(Fraction(picked-peer,n*UNIT)), wins=wins, cash_wins=cash_wins), touches


def rebuild():
    agreement = inputs()
    data = records(agreement)
    groups = defaultdict(list)
    for feed,micro,d,symbol,a,b,last in data:
        for window in (("full","restart") if d >= RESTART else ("full",)):
            for cohort in (("all","other") if symbol != "ZEC" else ("all",)):
                groups[window,feed,micro,f"{d.hour:02d}",cohort].append((d,last,a,b))
    result, touches = {}, {}
    for window,feed,micro,cohort in product(("full","restart"), FEEDS, MICROS, ("all","other")):
        parts = []
        for phase in PHASES:
            k = (window,feed,micro,phase,cohort)
            obs = groups[k]
            item, adjacent = summarize(obs)
            key = "|".join(k)
            result[key] = item
            touches[key] = adjacent
            parts.append(item)
            for parity in range(2):
                strict = [s for s in obs if (s[0]-FIRST).days % 2 == parity]
                if strict:
                    require(summarize(strict, True)[1] == 0, "Parity touch")
        # Only now use the earlier exact, unpartitioned totals as cross-checks.
        prior = agreement["comparisons"]["|".join((window,feed,micro))]
        expected = prior["exact" if cohort == "all" else "no_zec"]
        n = sum(x["n"] for x in parts)
        for name, old in (("picked","pick_net"),("peer","peer_net"),("diff","gap")):
            require(sum(Fraction(x[name])*x["n"] for x in parts) == Fraction(expected[old])*n,
                    "Phase recombination mismatch")
    require(len(result) == 64, "Phase coverage")
    return result, touches


def analyze(rows):
    # Supplied phase rows and rounded decision means are deliberately unused.
    return rebuild()[0]
