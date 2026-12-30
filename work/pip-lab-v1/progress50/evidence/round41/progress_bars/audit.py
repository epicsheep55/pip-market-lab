"""PIP-373. Reconcile matched daily accounts with the historical receipt chain."""
import csv
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "source/Accounts.csv": "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    "source/Receipt.json": "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    "source/Agreement.json": "a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3",
    "source/Cost-inputs.json": "5f88e41b15d5321b4c6a43a018d9d8ce05b6acef86850dfb3ab9340afa9ecf01",
    "source/Choices.json": "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    "source/Inputs.json": "070cabc6bff8b91dbaf97763def0e49643f445677d8b850a6ce951f1e0d86f30",
    "source/Plan.md": "c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420",
}
_WINDOWS = ("full", "restart")
_FEEDS = ("kucoin", "binance")
_KEYS = tuple(product(_WINDOWS, _FEEDS, ("0", "200")))
_START = D("8")


def _require(ok, why):
    if not ok:
        raise ValueError(why)


def _read(path):
    file = _ROOT / path
    _require(file.is_file() and file.resolve() == file and file.stat().st_size < 65536,
             "Unavailable account summary")
    data = file.read_bytes()
    _require(sha256(data).hexdigest() == SOURCES[path], "Changed account source " + path)
    return json.loads(data) if path.endswith(".json") else data.decode("utf-8")


def _chain(docs):
    agreement = docs["source/Agreement.json"]
    receipt = docs["source/Receipt.json"]
    links = {
        "source/Receipt.json": agreement["primary"],
        "source/Accounts.csv": receipt["files"]["Accounts.csv"],
        "source/Cost-inputs.json": receipt["inputs"],
        "source/Choices.json": docs["source/Cost-inputs.json"]["source/Choices.json"],
        "source/Inputs.json": docs["source/Choices.json"]["inputs"],
        "source/Plan.md": docs["source/Inputs.json"]["study"],
    }
    _require(all(SOURCES[k] == v for k, v in links.items()), "Broken plan or account link")
    _require(agreement["accounts"] == receipt["sizes"]["Accounts"] == 32
             and agreement["secondary"] != agreement["primary"], "Unexpected review scope")
    plan = docs["source/Plan.md"]
    _require(all(fragment in plan for fragment in (
        "August 1, 2025 through November 30, 2026", "August 1, 2026 with the same end",
        "Start each account at $8", "0 and 200 millionths of a dollar per side",
        "0.1% adverse pricing and 0.1% commission on each side",
        "same small passive SOL holding and cash", "100 priced sales per full history")),
        "Unknown terms or calendar")
    for window, count in (("full", 487*4), ("restart", 122*4)):
        _require(docs["source/Choices.json"]["overlap"][window]["dates"] == count,
                 "Unexpected review calendar")
    # Receipt.tests evaluates a different exit against daily. Recompute daily directly.


def _classify(cash, passive, gross, sales):
    return dict(above_cash=cash > _START, above_passive=cash > passive,
                passive_below_cash=passive < _START, at_least_100=sales >= 100,
                gross_loss=gross < 0, net_loss=cash < _START,
                positive_erased_by_cost=gross > 0 and cash <= _START)


def _audit(table):
    rows = {}
    for row in csv.DictReader(StringIO(table), strict=True):
        if row["mode"] != "daily" or row["signal"] != row["execution"]:
            continue
        key = (row["window"], row["signal"], row["micro"])
        _require(key in _KEYS and key not in rows, "Unexpected or repeated daily case")
        _require(row["missing"] == row["unresolved"] == row["extensions"] == "0",
                 "Daily record incomplete")
        rows[key] = row
    _require(set(rows) == set(_KEYS), "Missing matched daily case")
    counts = {window: {} for window in _WINDOWS}
    details = []
    for window, feed, micro in _KEYS:
        row = rows[window, feed, micro]
        cash, passive, gross, cost = (D(row[f]) for f in ("cash", "passive", "gross", "cost"))
        sales = int(row["sales"])
        fee = D(micro) / 1_000_000
        fixed = 2 * fee * sales
        _require(sales > 0 and cost >= fixed and cash == _START + gross - cost,
                 "Cash, gross change, or expense mismatch")
        _require(passive == D(rows[window, feed, "0"]["passive"]) - 2 * fee,
                 "Passive SOL charge mismatch")
        flags = _classify(cash, passive, gross, sales)
        for label, passed in flags.items():
            counts[window][label] = counts[window].get(label, 0) + int(passed)
        details.append(dict(window=window, feed=feed, micro=int(micro), sales=sales,
                            cash=str(cash), passive=str(passive), gross=str(gross),
                            cost=str(cost), fixed_in_cost=str(fixed), net=str(cash-_START),
                            over_passive=str(cash-passive)))
    return dict(full=counts["full"], restart=counts["restart"], cases=details)


def proof():
    docs = {path: _read(path) for path in SOURCES}
    _chain(docs)
    with localcontext() as ctx:
        ctx.prec = 50
        result = _audit(docs["source/Accounts.csv"])
    return dict(**result, review=(
        "Each window has four matched daily cases. All four restarts lost before costs "
        "and fell further after costs. Their 35 sales each are diagnostic. The 100-sale "
        "requirement applies to full histories only. Every passive SOL balance ended "
        "below $8, so beating it alone would not show a gain. Its extra charge is "
        "$0.0004 per round trip. Active costs include the fixed charges shown. These "
        "overlapping historical account totals do not independently establish prices."))
