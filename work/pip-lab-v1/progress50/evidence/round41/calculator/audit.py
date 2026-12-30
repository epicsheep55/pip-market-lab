"""Reconcile only the original eight same-source daily histories. No replay or pricing."""
import csv
from datetime import datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path


BASE = Path(__file__).resolve().parents[3]
FIRST = "source/"
SECOND = "evidence/round21/calculator/"
SOURCES = {
    FIRST+"Agreement.json": "a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3",
    FIRST+"check.py": "0486518e64a78fe105a7978839deb7c2f52e681fc43f7425af066d76c5f022d0",
    FIRST+"Receipt.json": "74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    FIRST+"Cost-inputs.json": "5f88e41b15d5321b4c6a43a018d9d8ce05b6acef86850dfb3ab9340afa9ecf01",
    FIRST+"Choices.json": "ce97131c58ebc7d38140ebe2793599f4d84fd0c97b925e1ded0e4f76274d413c",
    FIRST+"Inputs.json": "070cabc6bff8b91dbaf97763def0e49643f445677d8b850a6ce951f1e0d86f30",
    FIRST+"Plan.md": "c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420",
    FIRST+"Accounts.csv": "6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    FIRST+"Reviews.csv": "cf2169dc75f7ba50698b8811225885250b23887f4e8ff1d3a504226461dadc79",
    FIRST+"Sales.csv": "36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2",
    SECOND+"Receipt.json": "46c5ad792dd7ab2463241cfa28e10aa65a7756d08b988256ad2c05182c193e51",
    SECOND+"Frozen.json": "e312662bc31d036623be57e12dd52d216cf1834ee66b45f8c30cac2f546e027d",
    SECOND+"accounts.py": "fd5821972c2765dafc59f7ba3797feb94b2b3d73b9cb5cdaca2f4e83dabd578d",
    SECOND+"Accounts.csv": "c43940740e229539e1c972e485ba73ea3d1bc7b6f8f789c0070fd0b16bee814b",
    SECOND+"Reviews.csv": "e737906220736dcfbc6b1985ad60c46a070255fcc07b7b9d31eb56d1b50dc0b1",
    SECOND+"Sales.csv": "faa4cc72b072639adb3fcb375c8e634d4513c84d07ec85993b2a00d55f4dfe44",
}
KEY = ("window", "signal", "execution", "mode", "micro")
STUDIES = {(w, f, f, "daily", m) for w, f, m in product(("full", "restart"), ("kucoin", "binance"), ("0", "200"))}
TABLES = ("Accounts", "Reviews", "Sales")
ACCOUNT_NUMBERS = "cash passive sales no_best no_asset drawdown positive stops extensions unresolved missing".split()
SALE_NUMBERS = "units buy sell debit credit net settled extended cap".split()


def _need(condition, problem):
    if not condition:
        raise ValueError(problem)


def _load():
    data = {}
    for name, pin in SOURCES.items():
        content = (BASE / name).read_bytes()
        _need(sha256(content).hexdigest() == pin, "changed file " + name)
        if name.endswith(".json"):
            data[name] = json.loads(content)
        elif name.endswith(".csv"):
            data[name] = content
    return data


def _links(data):
    agreement = data[FIRST+"Agreement.json"]
    primary, secondary = (data[p+"Receipt.json"] for p in (FIRST, SECOND))
    _need(agreement["primary"] == SOURCES[FIRST+"Receipt.json"] and
          agreement["secondary"] == SOURCES[SECOND+"Receipt.json"] and
          agreement["program"] == SOURCES[FIRST+"check.py"], "agreement pin mismatch")
    _need(primary["inputs"] == SOURCES[FIRST+"Cost-inputs.json"] and
          data[FIRST+"Cost-inputs.json"][FIRST+"Choices.json"] == SOURCES[FIRST+"Choices.json"] and
          data[FIRST+"Choices.json"]["inputs"] == SOURCES[FIRST+"Inputs.json"] and
          data[FIRST+"Inputs.json"]["study"] == SOURCES[FIRST+"Plan.md"], "original plan linkage")
    _need(secondary["inputs"][SECOND+"Frozen.json"] == SOURCES[SECOND+"Frozen.json"] and
          secondary["source_sha256"] == SOURCES[SECOND+"accounts.py"] and
          data[SECOND+"Frozen.json"]["inputs"][FIRST+"Plan.md"] == SOURCES[FIRST+"Plan.md"],
          "independent plan linkage")
    _need(not secondary["failures"] and secondary["missing"] == secondary["unresolved"] == 0,
          "incomplete independent receipt")
    sizes = {}
    for table in TABLES:
        file = table + ".csv"
        _need(primary["files"][file] == SOURCES[FIRST+file] and
              secondary["outputs"][file] == SOURCES[SECOND+file], "ledger pin mismatch " + table)
        _need(primary["sizes"][table] == secondary["rows"][file] == agreement[table.lower()],
              "receipt size mismatch " + table)
        sizes[table] = primary["sizes"][table]
    return sizes


def _selected(raw, table, expected):
    reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = next(reader)
    _need(tuple(header[:5]) == KEY and len(set(header)) == len(header), "unexpected ledger key")
    count, rows = 0, {}
    for fields in reader:
        count += 1
        key = tuple(fields[:5])
        if key not in STUDIES:
            continue
        row = dict(zip(header, fields, strict=True))
        if table != "Accounts":
            key += (row["decision"],)
        _need(key not in rows, "duplicate " + table + " key")
        rows[key] = row
    _need(count == expected, "file row count mismatch " + table)
    return rows


def _compare(a, b, numbers, labels):
    for field in labels:
        _need(a[field] == b[field], "different " + field)
    for field in numbers:
        x, y = Decimal(a[field]), Decimal(b[field])
        _need(x.is_finite() and x == y, "different " + field)


def _audit(data):
    sizes = _links(data)
    pairs = {}
    for table in TABLES:
        a, b = (_selected(data[p+table+".csv"], table, sizes[table]) for p in (FIRST, SECOND))
        _need(a.keys() == b.keys(), "different key sets " + table)
        pairs[table] = a, b
    accounts, independent = pairs["Accounts"]
    reviews, checks = pairs["Reviews"]
    sales, trades = pairs["Sales"]
    _need(set(accounts) == STUDIES, "missing daily account")
    counts = {}
    for key in sorted(STUDIES):
        left, right = accounts[key], independent[key]
        _compare(left, right, ACCOUNT_NUMBERS, ())
        _need(left["top"] == right["best_asset"] and left["refused_close"] == right["failed_close"]
              and left["refused_open"] == right["failed_open"], "different account aliases")
        _need(Decimal(right["outstanding_debit"]) == 0 and
              int(left["extensions"]) == int(left["missing"]) == int(left["unresolved"]) == 0,
              "incomplete or extended daily record")
        start = datetime(2025 if key[0] == "full" else 2026, 8, 1)
        n = (datetime(2026, 12, 1) - start).days * 4
        expected = {key + ((start+timedelta(hours=6*i)).strftime("%Y-%m-%dT%H:%MZ"),) for i in range(n)}
        _need(expected == {k for k in reviews if k[:-1] == key} and n == int(right["reviews"]),
              "review clock mismatch")
        bought = {k for k in expected if reviews[k]["status"] == "bought"}
        _need(bought == {k for k in sales if k[:-1] == key} and len(bought) == int(left["sales"]),
              "unpaired sale")
        counts["|".join(key)] = dict(reviews=n, sales=len(bought))
    for key, row in reviews.items():
        _compare(row, checks[key], (), ("symbol", "status"))
    for key, row in sales.items():
        _compare(row, trades[key], SALE_NUMBERS, ("symbol", "entry", "exit", "reason"))
        _need(row["symbol"] == reviews[key]["symbol"] and int(row["extended"]) == 0, "sale review mismatch")
    return dict(agreement=SOURCES[FIRST+"Agreement.json"], primary=SOURCES[FIRST+"Receipt.json"],
                secondary=SOURCES[SECOND+"Receipt.json"], plan=SOURCES[FIRST+"Plan.md"],
                validated_files=len(SOURCES), matched=True, accounts=len(accounts), reviews=len(reviews),
                sales=len(sales), cases=counts,
                scope="Only daily cases with matching sources. The two receipts and six ledger hashes were checked. "
                      "Values were compared directly, without rerunning either calculator or repricing trades.")


def proof():
    return _audit(_load())


if __name__ == "__main__":
    print(json.dumps(proof(), indent=2))
