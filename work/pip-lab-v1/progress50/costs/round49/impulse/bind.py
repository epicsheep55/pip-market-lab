"""PIP-397. Verify the original PIP-388 ledgers and preserve every CSV string."""
from csv import DictReader
from datetime import datetime, timedelta, UTC
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


PINS = {
    "Release.json": "c9aba6a3dd7dea572ecf8a7a1dc23b653e9b9a3c1a2cac6c71ea2675ed16327c",
    "Agreement.json": "2d4a0f1640f1e20450995b5c423f919cd792a0733dcecf03f966018073e6ec0a",
    "Accounts.csv": "d3da2a1e828f38492ec720f936d6cf9aab210b0e8a2243e4ac1ee913d9c7b152",
    "Sales.csv": "6a93d440fd03e8d3fd3bf6f33364e21eee71f606098c48547873193111ba87f7",
}
INDEX = ["window", "feed", "micro"]
HEADERS = {
    "Accounts": INDEX + ("sales cash passive no_best no_asset top missing unresolved control positive "
                         "stops gross cost drawdown refused_close refused_open no_zec outstanding_debit "
                         "remaining_cash problem").split(),
    "Sales": INDEX + "decision symbol entry exit reason units buy sell debit credit net gross settled cap".split(),
}
CASES = frozenset(product(("full", "restart"), ("binance", "kucoin"), ("0", "200")))
HOUR = timedelta(hours=1)
END = datetime(2026, 12, 1, tzinfo=UTC)


def _need(condition, why):
    if not condition:
        raise ValueError(why)


def _pin(data, expected):
    _need(sha256(data).hexdigest() == expected, "Changed PIP-388 archive")
    return data


def _links(release, agreement):
    files = release["files"]
    _need(release["agreement"] == files["Agreement.json"] == PINS["Agreement.json"],
          "Unexpected agreement")
    for name in ("Accounts.csv", "Sales.csv"):
        _need(files[name] == agreement["files"][name] == PINS[name], "Primary ledger link")
        _need(files["critic/" + name] == agreement["critic"][name], "Independent ledger link")
    _need(files["Freeze.json"] == agreement["freeze"] and files["reconcile.py"] == agreement["program"]
          and files["critic/Receipt.json"] == agreement["critic_receipt"], "Unmatched frozen method")
    _need(release["historical"] is True and release["overlapping"] is True
          and agreement["fresh_account_at_both_starts"] is True
          and all(doc["accepted_for_live_use"] is False and doc["new_quote_pairs"] == 0
                  for doc in (release, agreement)), "Different historical scope")
    _need(release["verified"] == agreement["verified"] and release["key"] == INDEX
          and release["cases"] == release["verified"]["Accounts"] == len(CASES)
          and set(agreement["comparisons"]) == {"|".join(k) for k in CASES}, "Invalid case manifest")


def _table(raw, name, expected):
    reader = DictReader(StringIO(raw.decode("utf-8"), newline=""), strict=True)
    _need(reader.fieldnames == HEADERS[name], "Unexpected " + name + " header")
    rows = list(reader)
    _need(len(rows) == expected and all(None not in row and None not in row.values() for row in rows),
          "Changed " + name + " shape")
    return rows


def _key(row):
    key = tuple(row.get(field) for field in INDEX)
    _need(key in CASES, "Unexpected account scope")
    return key


def _timestamp(text):
    stamp = datetime.fromisoformat(text)
    _need(stamp.utcoffset() == timedelta(0) and not (stamp.minute or stamp.second or stamp.microsecond),
          "Not a UTC hour")
    return stamp


def _validate(accounts, sales, comparisons):
    # Match by all three keys. A repeated decision across overlapping windows
    # is legitimate. A repeat within a case is an error (reconcile.py:35-48).
    by_key = {_key(account): account for account in accounts}
    _need(len(accounts) == len(CASES) and by_key.keys() == CASES, "Missing or duplicate account")
    grouped = {k: [] for k in CASES}
    for row in sales:
        grouped[_key(row)].append(row)
    for key, account in by_key.items():
        counts = comparisons["|".join(key)]["counts"]
        rows = grouped[key]
        _need(len(rows) == int(account["sales"]) == counts["bought"], "Missing or excess sales")
        _need(account["missing"] == account["unresolved"] == "0" and not account["problem"]
              and D(account["outstanding_debit"]) == 0, "Unresolved or unpriced case")
        start = datetime(2025 if key[0] == "full" else 2026, 8, 1, tzinfo=UTC)
        previous = start - HOUR
        cash, gross = D(8), D(0)
        for row in rows:
            decision, entry, end = (_timestamp(row[k]) for k in ("decision", "entry", "exit"))
            _need(start <= decision and previous < decision and decision.hour % 6 == 0
                  and entry == decision + HOUR and entry <= end <= entry + 24*HOUR < END,
                  "Duplicate, overlapping or out-of-scope daily sale")
            _need(row["symbol"] in {"BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC"}
                  and row["reason"] == ("time" if end == entry + 24*HOUR else "stop"),
                  "Invalid original sale")
            previous = end
            values = {k:D(row[k]) for k in HEADERS["Sales"][8:]}
            _need(all(v.is_finite() for v in values.values()) and
                  all(values[k] > 0 for k in ("units", "buy", "sell", "debit", "credit", "cap")),
                  "Incomplete sale values")
            _need(values["net"] == values["credit"] - values["debit"], "Unmatched net")
            cash += values["net"]
            gross += values["gross"]
            _need(cash == values["settled"], "Unmatched settled cash")
        _need(cash == D(account["cash"]) == D(account["remaining_cash"])
              and gross == D(account["gross"]) and gross + 8 - cash == D(account["cost"]),
              "Original account totals disagree")


def load(p: Path) -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    root = p / "ideas" / "round47"
    raw = {name:_pin((root/name).read_bytes(), pin) for name,pin in PINS.items()}
    release, agreement = (json.loads(raw[name]) for name in ("Release.json", "Agreement.json"))
    _links(release, agreement)
    accounts, sales = (_table(raw[name + ".csv"], name, release["verified"][name])
                       for name in ("Accounts", "Sales"))
    with localcontext(prec=100):
        _validate(accounts, sales, agreement["comparisons"])
    return accounts, sales


def tests():
    """Synthetic scopes only. The dates intentionally overlap at both starts."""
    accounts, sales, comparisons = [], [], {}
    for key in sorted(CASES):
        scope = dict(zip(INDEX, key, strict=True))
        comparisons["|".join(key)] = {"counts":{"bought":1}}
        accounts.append(dict(scope, sales="1", cash="8.01", gross=".02", cost=".01", problem="",
                             missing="0", unresolved="0", outstanding_debit="0", remaining_cash="8.01"))
        sales.append(dict(scope, decision="2026-08-01T00:00Z", entry="2026-08-01T01:00Z",
                          exit="2026-08-02T01:00Z", reason="time", symbol="ETH", units="1",
                          buy=".49", sell=".52", debit=".50", credit=".51", net=".01", gross=".02",
                          settled="8.01", cap=".62"))
    verified = dict(Accounts=8, Sales=8)
    files = {"Agreement.json":PINS["Agreement.json"], "Freeze.json":"f", "reconcile.py":"p",
             "critic/Receipt.json":"c", "critic/Accounts.csv":"a", "critic/Sales.csv":"s",
             "Accounts.csv":PINS["Accounts.csv"], "Sales.csv":PINS["Sales.csv"]}
    common = dict(verified=verified, accepted_for_live_use=False, new_quote_pairs=0)
    release = dict(common, files=files, agreement=PINS["Agreement.json"], key=INDEX,
                   historical=True, overlapping=True, cases=8)
    agreement = dict(common, comparisons=comparisons, files=files, freeze="f", program="p",
                     critic_receipt="c", fresh_account_at_both_starts=True,
                     critic={"Accounts.csv":"a", "Sales.csv":"s"})
    _links(release, agreement)
    _validate(accounts, sales, comparisons)
    header = ",".join(HEADERS["Sales"]) + "\n"
    body = (header + ",".join(sales[0][k] for k in HEADERS["Sales"]) + "\n").encode("ascii")
    assert _table(body, "Sales", 1) == sales[:1]
    assert _pin(body, sha256(body).hexdigest()) == body
    failures = [
        (_pin, (body + b" ", sha256(body).hexdigest())),
        (_links, (release | {"agreement":"other"}, agreement)),
        (_links, (release, agreement | {"critic":{"Accounts.csv":"a","Sales.csv":"wrong"}})),
        (_links, (release, agreement | {"comparisons":{}})),
        (_table, (body, "Sales", 2)),
        (_table, (body.replace(b"entry", b"other"), "Sales", 1)),
        (_validate, (accounts[1:], sales, comparisons)),
        (_validate, ([accounts[1]] + accounts[1:], sales, comparisons)),
        (_validate, (accounts, sales[1:], comparisons)),
        (_validate, (accounts, sales + sales[:1], comparisons)),
    ]
    for patch in (dict(unresolved="1"), dict(missing="1"), dict(outstanding_debit=".1"),
                  dict(problem="missing"), dict(remaining_cash="8"), dict(micro="100")):
        failures.append((_validate, ([accounts[0] | patch] + accounts[1:], sales, comparisons)))
    for patch in (dict(feed="unmatched"), dict(settled="8"), dict(net=".10"),
                  dict(entry="2026-08-01T00:00Z"), dict(decision="2026-12-01T00:00Z"),
                  dict(reason="stop"), dict(units="0"), dict(credit="NaN")):
        failures.append((_validate, (accounts, [sales[0] | patch] + sales[1:], comparisons)))
    # A duplicate must also fail when both reported counts have been increased.
    modified = comparisons | {"|".join(sorted(CASES)[0]):{"counts":{"bought":2}}}
    failures.append((_validate, ([accounts[0] | {"sales":"2"}] + accounts[1:],
                                 sales[:1] + sales, modified)))
    for index, (fn, args) in enumerate(failures):
        try:
            fn(*args)
        except ValueError:
            continue
        raise AssertionError(f"Invalid synthetic source accepted at case {index}")
    return 4 + len(failures)
