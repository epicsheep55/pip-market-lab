"""PIP-430. Independent chronological accounts using the sealed PIP-426 rational lot."""
import csv
import io
import json
from fractions import Fraction as F
from hashlib import sha256
from itertools import product
from pathlib import Path
from runpy import run_path


ROOT = Path(__file__).resolve().parents[3]
SOURCE = ROOT / "ideas/round59"
EXTENSION = Path(__file__).resolve().parents[1] / "extension"
AGREEMENT = "8476698d630c2a72163514546deddd62ee9d14f9286b0b68b1d74c46b17b59eb"
PIN = "84705540b84415c7a43055abbba1071226285e77e70e09cf91c2612f5cc0a14e"
RECOVERY = "55ed0efadbf8510ea608110a63d37f51a89060873d6485e0abfd5c160ae07b87"
RECEIPT = "0e8378113524acf8e7a701f64c1c6a2496a0e9e7ee5c85d838bc9f4a8e17278d"
DELTA = "b08f467bd44bd75a0ccd986052cdbe4cf871bb6dcc6989763e24d9e44cc03171"
FEEDS = ("kucoin", "binance")
FEES = ("0", "200")
START = {"full": 487224, "restart": 495984}
END = 498912
REVIEW = ("decision", "symbol", "status")
SALE = ("decision", "symbol", "entry", "exit", "reason", "units", "buy", "sell",
        "debit", "credit", "net", "gross", "settled", "cap")


def require(ok, info):
    if not ok:
        raise ValueError(info)


def checked(path, digest):
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, ("unsupported file", path.name))
    return data


def table(path, digest):
    with io.TextIOWrapper(io.BytesIO(checked(path, digest)), encoding="ascii", newline="") as raw:
        yield from csv.DictReader(raw, strict=True)


def library():
    path = SOURCE / "critic/check.py"
    checked(path, PIN)
    old = run_path(str(path))
    require(old["START"] == START and old["END"] == END and old["FEEDS"] == FEEDS, "calendar")
    return old


def inputs(old):
    manifest = json.loads(checked(SOURCE / "Agreement.json", AGREEMENT))
    receipt = json.loads(checked(SOURCE / "recovery/Receipt.json", RECOVERY))
    require(receipt["files"]["Hours.csv"] == manifest["hours"] and
            receipt["choices"] == manifest["schedule"] == old["CHOICES"] and
            manifest["entry_delay_hours"] == 1 and manifest["hold_hours"] == 72
            and not any(receipt[k] for k in ("missing", "duplicates", "invalid", "conflicts"))
            and not manifest["missing"] and not manifest["unresolved"], "PIP-426 release")
    raw = json.loads(checked(ROOT.parent / "teams/quantity_hold/Rules.json", manifest["rules"]))
    require(set(raw) == set(old["NAMES"]), "sealed symbols")
    rules = {s: {k: F(v) for k,v in r.items()} for s,r in raw.items()}
    order = range(START["full"], END, 6)
    choices = {f: {} for f in FEEDS}
    source = table(ROOT / "ideas/round47/breadth/Choices.csv", manifest["schedule"])
    for d, row in zip(order, source, strict=True):
        require(row["decision"] == old["iso"](d), ("choice time", d))
        for f in FEEDS:
            require(not row[f] or row[f] in rules, ("symbol", d))
            choices[f][d] = row[f]
    hours = {old["iso"](h): h for h in range(START["full"]-1, END)}
    return manifest, rules, choices, hours


def coverage(picks):
    required = set()
    for d, s in picks.items():
        if s and d+73 < END:
            required.add((s, d-1))
            required.update((s, h) for h in range(d+1, d+74))
    return required


def add_hours(book, rows, execution, expected, hours):
    for r in rows:
        require(r["feed"] in FEEDS, "unknown feed")
        if r["feed"] != execution:
            continue
        k = r["symbol"], hours[r["hour"]]
        require(k in expected and k not in book, ("unexpected or repeated hour", execution, k))
        o, low, close = (F(r[f]) for f in ("open", "low", "close"))
        require(0 < low <= min(o, close), ("invalid hour", execution, k))
        book[k] = o, low, close
    require(book.keys() == expected, ("incomplete hourly support", execution, len(book), len(expected)))


def base_book(meta, choices, execution, hours):
    book = {}
    source = table(SOURCE / "recovery/Hours.csv", meta["hours"])
    add_hours(book, source, execution, coverage(choices[execution]), hours)
    return book


def replay(old, rules, picks, book, first, end, micro):
    # The original clock is independent of both fills and the execution feed.
    iso, money, value = old["iso"], old["money"], old["value"]
    free, fee = F(8), F(int(micro), 10**6)
    reviews, sales = [], []
    due, credit = first-1, F(0)
    for d in range(first, end, 6):
        if d > due:
            free += credit
            credit = F(0)
        ticker = picks[d]
        decision = iso(d)
        if not ticker:
            status = "blank"
        elif d <= due:
            status = "busy"
        elif d+73 >= end:
            status = "late"
        else:
            cap = min(free / 10, F(62, 100))
            status, lot, exit_hour = value(book, rules[ticker], ticker, d, fee, cap)
            if lot is None:
                require(status in ("close", "open") and exit_hour is None, ("refusal", d))
            else:
                require(status == "bought" and d+1 <= exit_hour <= d+73 and lot["entry"] == iso(d+1)
                        and lot["exit"] == iso(exit_hour) and 0 < lot["debit"] <= cap
                        and lot["net"] == lot["credit"] - lot["debit"], ("lot", d))
                due, credit = exit_hour, lot["credit"]
                free -= lot["debit"]
                sale = dict(lot, decision=decision, symbol=ticker, settled=free+credit)
                sales.append({k: money(sale[k]) for k in SALE})
        reviews.append(dict(decision=decision, symbol=ticker, status=status))
    require(due < end, ("unsettled", due))
    cash = free + credit
    require(cash == 8 + sum(F(r["net"]) for r in sales), "signed balance")
    return dict(reviews=reviews, sales=sales, cash=money(cash))


def expected(meta):
    cases = {k: {"Accounts": [], "Reviews": [], "Sales": []}
             for k in product(START, FEEDS, FEES)}
    for name in ("Accounts", "Reviews", "Sales"):
        file = name + ".csv"
        count = 0
        for r in table(SOURCE / file, meta["files"][file]):
            cases[r["window"], r["feed"], r["micro"]][name].append(r)
            count += 1
        require(count == meta["verified"][name], ("control row count", name))
    return cases


def reconcile(k, actual, rows):
    account, = rows["Accounts"]
    require(not account["problem"] and not any(F(account[f]) for f in
            ("missing", "unresolved", "outstanding_debit")) and
            F(account["cash"]) == F(actual["cash"]) == F(account["remaining_cash"])
            and int(account["sales"]) == len(actual["sales"]), ("control account", k))
    for a, r in zip(actual["reviews"], rows["Reviews"], strict=True):
        require(a == {f:r[f] for f in REVIEW}, ("review", k, a["decision"]))
    for a, r in zip(actual["sales"], rows["Sales"], strict=True):
        for f in SALE:
            same = a[f] == r[f] if f in SALE[:5] else F(a[f]) == F(r[f])
            require(same, ("control sale", k, r["decision"], f))


def diagonals(old, meta, rules, choices, hours):
    originals = expected(meta)
    out = {}
    for feed in FEEDS:
        book = base_book(meta, choices, feed, hours)
        for window, micro in product(START, FEES):
            key = window, feed, feed, micro
            case = replay(old, rules, choices[feed], book, START[window], END, micro)
            reconcile(key, case, originals[window, feed, micro])
            out[key] = case
        del book
    require(len(out) == 8, "diagonal coverage")
    return out


def analyze():
    old = library()
    meta, rules, choices, hours = inputs(old)
    cases = diagonals(old, meta, rules, choices, hours)
    receipt = json.loads(checked(EXTENSION / "Receipt.json", RECEIPT))
    require(receipt["agreement"] == AGREEMENT and receipt["prior_receipt"] == RECOVERY
            and receipt["files"]["Delta.csv"] == DELTA and receipt["hours"] == meta["hours"]
            and receipt["schedule"] == meta["schedule"] and receipt["freeze"] == meta["freeze"]
            and not any(receipt[k] for k in ("missing", "invalid", "duplicates")), "Delta receipt")
    original = added = 0
    for signal, execution in (FEEDS, FEEDS[::-1]):
        book = base_book(meta, choices, execution, hours)
        original += len(book)
        needed = coverage(choices[signal])
        extra = needed.difference(book)
        counts = receipt["counts"][f"{signal}|{execution}|full"]
        require(counts["required"] == len(needed) and counts["delta"] == len(extra),
                ("cross coverage", signal))
        added += len(extra)
        add_hours(book, table(EXTENSION / "Delta.csv", DELTA), execution, needed.union(book), hours)
        for window, micro in product(START, FEES):
            cases[window, signal, execution, micro] = replay(
                old, rules, choices[signal], book, START[window], END, micro)
        del book, needed, extra
    require(original == receipt["original_rows"] and added == receipt["rows"] and len(cases) == 16,
            "cross coverage totals")
    return cases
