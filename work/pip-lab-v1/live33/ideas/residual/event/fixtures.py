"""Synthetic-only PIP-464 event source probes. All ledger reads are in memory."""
import csv
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from runpy import run_path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
FILE = HERE/"verify.py"
PIN = "741a0294ce4f5604397616d0acd6457eb213f5301b759002a5aca06ee1b2cbac"
assert sha256(FILE.read_bytes()).hexdigest()==PIN
API = run_path(str(FILE))
MAIN, LAB, OLD = (API[k] for k in ("MAIN","LAB","OLD"))
TARGET = API["EVENT"]
EXPECT = {("kucoin","0"):D(0), ("kucoin","200"):D(".000000000001"),
          ("binance","0"):D("-.000000000001"), ("binance","200"):D(".000000000100")}
NEGATIVE = ("missing_results_with_stale_accounts","tampered_results","unmatched_event",
            "duplicate_event","wrong_ticker","missing_case","missing_original","duplicate_original")


def digest(data):
    return sha256(data).hexdigest()


def table(rows):
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]),lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("ascii")


def fixtures(fault):
    """Reissue synthetic receipts after semantic mutations, before the tamper probe."""
    accounts, diagonal, ledger, prior = [], [], [], []
    for w,s,e,m in API["CASES"]:
        is_full = w=="full"
        dx = EXPECT[s,m] if e=="kucoin" else D(0)
        gain = D(".05") if e=="kucoin" else D(".02")
        cash = 8+gain+dx if is_full else D(8)
        tag = dict(window=w,signal=s,execution=e,micro=m)
        old = dict(window=w,feed=s,micro=m)
        values = dict(cash=cash,missing=0,unresolved=0,sales=2 if is_full else 0)
        accounts.append(dict(**tag,**values))
        if s==e:
            diagonal.append(dict(**old,**values))
        if not is_full:
            continue
        identity = old if s==e else tag
        event = dict(**identity,decision=TARGET,symbol="ZEC",entry="2025-10-08T19:00Z",hours=72,net=gain)
        rest = dict(**identity,decision="2025-11-01T06:00Z",symbol="BTC",
                    entry="2025-11-01T07:00Z",hours=24,net=dx)
        if (s,e,m)==("kucoin","binance","200"):
            if fault=="unmatched_event":
                # Every other full account still contains the correct date and ticker.
                event["decision"]="2025-10-08T12:00Z"
            elif fault=="duplicate_event":
                # Keep the booked count and cash unchanged.
                rest = dict(event,net=dx)
            elif fault=="wrong_ticker":
                event["symbol"]="ETH"
        (prior if s==e else ledger).extend((event,rest))
    if fault=="missing_case":
        accounts.pop(1)
    if fault=="missing_original":
        diagonal.pop(0)
    if fault=="duplicate_original":
        diagonal.append(dict(diagonal[0]))
    agenda = [dict(feed=f,decision=TARGET,symbol="ZEC",hours=72) for f in API["FEEDS"]]
    store = {}
    def receipt(root,items):
        pins = {}
        for name,records in items.items():
            store[root/name] = table(records)
            pins[name] = digest(store[root/name])
        return json.dumps(dict(files=pins,missing=0,unresolved=0)).encode()
    store[MAIN/"event/Scope.md"] = b"synthetic event"
    store[MAIN/"Run.json"] = receipt(MAIN,{"Results.csv":accounts,"Sales.csv":ledger})
    store[OLD/"Result.json"] = receipt(OLD,{"Accounts.csv":diagonal,"Sales.csv":prior,
                                        "breadth/Schedule.csv":agenda})
    pins = dict(SCOPE=digest(store[MAIN/"event/Scope.md"]),RUN=digest(store[MAIN/"Run.json"]),
                RELEASE=digest(store[OLD/"Result.json"]))
    challenge = LAB/"live33/challenge/Agreement.json"
    store[challenge] = json.dumps(dict(inputs=[pins["RUN"]],complete=True,matched=16,missing=0,
                               unresolved=0,all_durations_matched=True,all_purchase_terms_matched=True)).encode()
    pins["AGREED"] = digest(store[challenge])
    if fault=="missing_results_with_stale_accounts":
        store[MAIN/"Accounts.csv"] = store.pop(MAIN/"Results.csv")
    if fault=="tampered_results":
        store[MAIN/"Results.csv"] += b"\n"
    return store,pins


def evaluate(fault="",guard=None):
    store,pins = fixtures(fault)
    def fake(path):
        if path not in store:
            raise FileNotFoundError(str(path.name))
        return store[path]
    if guard is not None:
        pins["rows"] = guard
    with patch.object(Path,"read_bytes",fake),patch.dict(API["render"].__globals__,pins):
        result = API["render"]()
    return list(csv.DictReader(StringIO(result.decode("ascii"))))


def probe(guard=None):
    rows = evaluate(guard=guard)
    assert len(rows)==4
    for r in rows:
        delta = EXPECT[r["signal"],r["micro"]]
        assert D(r["remaining"])==delta and int(r["positive"])==int(delta>0)
    rejected, slipped = {}, []
    for fault in NEGATIVE:
        try:
            evaluate(fault,guard)
        except (AssertionError,FileNotFoundError,ValueError,KeyError) as exc:
            rejected[fault] = type(exc).__name__
        else:
            slipped.append(fault)
    return dict(rejected=rejected,accepted_mutations=slipped,
                signs={r["remaining"]:int(r["positive"]) for r in rows})


if __name__=="__main__":
    print(json.dumps(probe(),indent=2,sort_keys=True))
