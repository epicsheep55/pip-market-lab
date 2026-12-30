"""Verify eight archived changes without evaluating prices, trades or outcomes.

Dependencies under progress50 are ops/Ninth.json and each listed ideas round's
Release.json, Agreement.json, Accounts.csv and Sales.csv. Ninth covers every
account table but only the last release and sale table. Pin each release here.
"""
import csv
import io
import json
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path


NINTH = "9a4ef0b4e93e197f31d48e90f6fd9f090d27238ed31a6a8afc474b982c3e4fa9"
RELEASES = {
    "25": "da377de3f68d1d13aa03a43f44ed0e0b032cde79aa44936bd9453e4bfc09ee5c",
    "27": "4dae1f42bc6f1bf52d2aac6e2b3e6a1dcdca05a9e3c0ef607e1ef166939300a7",
    "29": "63e3afdafebb467b1db4d8470bcacf0bd840f6d14bf36842648d8f6256e34f48",
    "31": "e06d66d14262b897021753085f917d180bb00085bdbd99063f5194de6ae4a95e",
    "35": "37313d68258fd209ef537814fdf479a65a0ec4a4e10a313b32be1361ac52a623",
    "37": "5bde6a05dde7eb42101d04f8d643d4a8c989ab5818f5dbf921ae2fc09e6a10ca",
    "41": "49aa0544fc879b16d20231013eb15657630a85c3f84495aa5b9faa0c237fc907",
    "43": "575cc2cd671556c51829d3a5f717ead492600ec01ebe097c9664cee97279a3dc",
}
KEY = ("window", "feed", "micro")
CASES = frozenset(product(("full", "restart"), ("kucoin", "binance"), ("0", "200")))


def _need(valid, reason):
    if not valid:
        raise ValueError(reason)


def _checked(blob, expected):
    _need(sha256(blob).hexdigest() == expected, "Archived input changed")
    return blob


def _table(blob, required):
    rows = csv.reader(io.StringIO(blob.decode("utf-8-sig"), newline=""), strict=True)
    header = next(rows, [])
    _need(len(set(header)) == len(header) and all(header) and set(required) <= set(header),
          "Invalid CSV header")
    result = []
    for row in rows:
        _need(len(row) == len(header), "Ragged CSV row")
        result.append(dict(zip(header, row, strict=True)))
    return result


def _coverage(accounts, sales, counts):
    _need(len(accounts) == counts["Accounts"] == 8 and len(sales) == counts["Sales"],
          "Agreement count mismatch")
    expected = {}
    for row in accounts:
        key = tuple(row[k] for k in KEY)
        _need(key in CASES and key not in expected, "Invalid or repeated case")
        _need(row["sales"].isascii() and row["sales"].isdigit(), "Invalid sale count")
        expected[key] = int(row["sales"])
    _need(expected.keys() == CASES, "Missing account case")
    seen, actual = set(), Counter()
    for row in sales:
        key = tuple(row[k] for k in KEY)
        decision = row["decision"]
        _need(key in CASES and decision.strip() and (key, decision) not in seen,
              "Invalid or repeated sale key")
        seen.add((key, decision))
        actual[key] += 1
    _need(all(actual[key] == expected[key] for key in CASES), "Sales allocated to incorrect cases")


def _bind(rule, ninth, release, agreement):
    prefix = "ideas/round" + rule + "/"
    files = release["files"]
    inputs = ninth["inputs"]
    _need(release["cases"] == 8 and (rule == "43" or tuple(release["key"]) == KEY),
          "Release key mismatch")
    _need(all(ninth["stats"][rule][window]["cases"] == 4 for window in ("full", "restart")),
          "Prior case count mismatch")
    _need(inputs[prefix + "Accounts.csv"] == files["Accounts.csv"], "Prior account pin mismatch")
    if rule == "43":
        _need(inputs[prefix + "Release.json"] == RELEASES[rule]
              and inputs[prefix + "Sales.csv"] == files["Sales.csv"], "Prior sale release mismatch")
    for filename in ("Accounts.csv", "Sales.csv"):
        _need(files[filename] == agreement["files"][filename], "Agreement file pin mismatch")
    if "agreement" in release:
        _need(release["agreement"] == files["Agreement.json"], "Agreement pin mismatch")
    if "verified" in release:
        _need(agreement["verified"] == release["verified"], "Release counts mismatch")


def load(p: Path, rule: str):
    _need(type(rule) is str and rule in RELEASES, "Unknown change")
    root = p.resolve()

    def read(relative, pin):
        path = root / relative
        _need(path.resolve() == path and path.is_file(), "Unexpected archive path")
        return _checked(path.read_bytes(), pin)

    prefix = "ideas/round" + rule + "/"
    ninth = json.loads(read("ops/Ninth.json", NINTH))
    release = json.loads(read(prefix + "Release.json", RELEASES[rule]))
    files = release["files"]
    agreement = json.loads(read(prefix + "Agreement.json", files["Agreement.json"]))
    _bind(rule, ninth, release, agreement)
    accounts = _table(read(prefix + "Accounts.csv", files["Accounts.csv"]), (*KEY, "sales"))
    sales = _table(read(prefix + "Sales.csv", files["Sales.csv"]), (*KEY, "decision"))
    _coverage(accounts, sales, agreement["verified"])
    return accounts, sales


def tests():
    """Synthetic bytes and manifests only, no reads of the real tables."""
    account_header = b"window,feed,micro,sales,budget\n"
    sale_header = b"window,feed,micro,decision\n"
    rows = [",".join(key).encode("ascii") for key in sorted(CASES)]
    account_blob = account_header + b"".join(line + b",1,0.6200\n" for line in rows)
    sale_blob = sale_header + b"".join(line + b",one\n" for line in rows)
    accounts = _table(account_blob, (*KEY, "sales"))
    sales = _table(sale_blob, (*KEY, "decision"))
    counted = {"Accounts": 8, "Sales": 8}
    _coverage(accounts, sales, counted)
    assert tuple(accounts[0]) == (*KEY, "sales", "budget") and accounts[0]["budget"] == "0.6200"
    assert all(type(v) is str for row in accounts + sales for v in row.values())
    assert _checked(sale_blob, sha256(sale_blob).hexdigest()) == sale_blob
    files = {"Accounts.csv": "a", "Sales.csv": "s", "Agreement.json": "g"}
    agreement = {"verified": counted, "files": files}
    release = dict(cases=8, key=list(KEY), files=files, verified=counted, agreement="g")
    windows = dict(full=dict(cases=4), restart=dict(cases=4))
    ninth = dict(stats={"25": windows, "43": windows}, inputs={
        "ideas/round25/Accounts.csv": "a", "ideas/round43/Accounts.csv": "a",
        "ideas/round43/Sales.csv": "s", "ideas/round43/Release.json": RELEASES["43"]})
    _bind("25", ninth, release, agreement)
    _bind("43", ninth, dict(cases=8, files=files), agreement)
    count = 6

    def rejected(fn, *args):
        nonlocal count
        try:
            fn(*args)
        except ValueError:
            count += 1
        else:
            raise AssertionError("Invalid synthetic archive accepted")

    rejected(_checked, sale_blob + b" ", sha256(sale_blob).hexdigest())
    rejected(_table, b"window,window\nx,y\n", ("window",))
    rejected(_table, b"window,feed\nx\n", ("window",))
    rejected(_table, b"window,feed\nx,y\n", KEY)
    rejected(_coverage, accounts[:-1], sales, counted)
    rejected(_coverage, accounts[:-1] + [accounts[0]], sales, counted)
    rejected(_coverage, [dict(accounts[0], micro="0200")] + accounts[1:], sales, counted)
    rejected(_coverage, [dict(accounts[0], sales="-1")] + accounts[1:], sales, counted)
    rejected(_coverage, accounts, sales[:-1], counted)
    rejected(_coverage, accounts, sales[:-1] + [sales[0]], counted)
    rejected(_coverage, accounts, sales[:-1] + [dict(sales[0], decision="two")], counted)
    rejected(_coverage, accounts, sales[:-1] + [dict(sales[-1], feed="other")], counted)
    rejected(_coverage, accounts, sales[:-1] + [dict(sales[-1], decision="")], counted)
    rejected(_bind, "25", ninth, dict(release, key=["window"]), agreement)
    rejected(_bind, "25", ninth, dict(release, cases=7), agreement)
    rejected(_bind, "25", ninth, dict(release, agreement="different"), agreement)
    rejected(_bind, "25", ninth, dict(release, verified=dict(counted, Sales=9)), agreement)
    rejected(_bind, "25", ninth, release, dict(agreement, files={**files, "Sales.csv": "other"}))
    for rule, name in (("25", "Accounts.csv"), ("43", "Sales.csv"), ("43", "Release.json")):
        changed = {**ninth["inputs"], "ideas/round" + rule + "/" + name: "other"}
        rejected(_bind, rule, dict(ninth, inputs=changed), release, agreement)
    rejected(load, Path("."), "26")
    rejected(load, Path("."), "../25")
    return count
