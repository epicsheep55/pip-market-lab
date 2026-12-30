"""PIP-373. Independent arithmetic on the eight same-feed daily controls."""
from csv import DictReader
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import re

BASE = Path(__file__).resolve().parents[2]
SOURCES = {
    "source/Accounts.csv":"6cbf4b86f02b315da5ca07309f7604668a5e5f1be5b58ed8fcc8a8d23534c112",
    "source/Sales.csv":"36a1ac9e7ba66f92f423a8553ded63f8b64b7f019ea743fba7a17ab646b3abb2",
    "source/Reviews.csv":"cf2169dc75f7ba50698b8811225885250b23887f4e8ff1d3a504226461dadc79",
    "source/Picks.csv":"25300349d5f50a91ab4ef2e4db39c98424e913425439aa3331cd031a665ed993",
    "source/Receipt.json":"74e11cc6950d4400d2b118b53271ed85069d81a729e938c4e7193c677de261f9",
    "source/Agreement.json":"a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3",
    "source/Plan.md":"c7cee948f3e265dfe054a42bddf22443416b5a0db95fb82217003c1384435420",
}
WINDOWS = ("full","restart")
MATCHES = {(feed,extra) for feed in ("kucoin","binance") for extra in ("0","200")}
FIELDS = set("window signal execution mode micro sales cash passive no_best no_asset top drawdown positive stops extensions gross cost no_zec missing unresolved refused_close refused_open".split())
WHOLE = "sales positive stops refused_close refused_open".split()
AMOUNTS = "cash passive no_best no_asset drawdown gross cost no_zec".split()
COLUMNS = ("cash","passive","no_best","no_asset","sales","extra")
NUMBER = re.compile(r"-?(?:0|[1-9][0-9]{0,30})(?:[.][0-9]{1,40})?")


def _check(ok,reason):
    if not ok:
        raise ValueError(reason)


def _file(name):
    path = BASE/name
    _check(path.is_file() and path.resolve() == path,"missing or moved archive")
    raw = path.read_bytes()
    _check(sha256(raw).hexdigest() == SOURCES[name],"archive differs from publication")
    return raw


def _selected(row):
    return row["mode"] == "daily" and row["signal"] == row["execution"]


def _validate(row):
    _check(type(row) is dict and set(row)==FIELDS and all(type(v) is str for v in row.values()),
           "requires the archived account fields")
    _check(_selected(row) and row["window"] in WINDOWS and (row["signal"],row["micro"]) in MATCHES,
           "requires matched daily account")
    _check(row["missing"]==row["unresolved"]==row["extensions"]=="0","incomplete or extended sale")
    _check(all(re.fullmatch(r"0|[1-9][0-9]{0,10}",row[key]) for key in WHOLE),"malformed count")
    _check(all(NUMBER.fullmatch(row[k]) for k in AMOUNTS),"malformed money")
    _check(row["top"] in {"","BNB","BTC","ETH","SOL","TAO","XRP","ZEC"},"unrecognized coin")
    cash = D(row["cash"])
    sales = int(row["sales"])
    _check(max(int(row["positive"]),int(row["stops"]))<=sales,"unreconciled count")
    _check(cash == 8+D(row["gross"])-D(row["cost"]) and D(row["drawdown"])>=0
           and D(row["cost"])>=D(row["micro"])*2*sales/1_000_000,"cost or cash discrepancy")
    _check(max(D(row["no_best"]),D(row["no_asset"]))<=cash,"negative removal")
    _check(bool(row["top"]) == (D(row["no_asset"]) < cash),"wrong strongest coin label")
    return dict(cash=cash>8, passive=cash>D(row["passive"]), no_best=D(row["no_best"])>8,
                no_asset=D(row["no_asset"])>8,sales=sales>=100,extra=cash>8 and row["micro"]=="200")


def counts(rows):
    """A window has four distinct controls. The extra-charge slice contains only two."""
    _check(type(rows) is list and len(rows)==4,"need exactly four cases")
    with localcontext() as ctx:
        ctx.prec=100
        flags=[_validate(row) for row in rows]
    _check(len({row["window"] for row in rows})==1,"mixed windows")
    _check({(r["signal"],r["micro"]) for r in rows}==MATCHES,"missing or duplicated case")
    return {name:sum(case[name] for case in flags) for name in COLUMNS}


def selected():
    source = {name:_file(name) for name in SOURCES}
    agreement = json.loads(source["source/Agreement.json"])
    receipt = json.loads(source["source/Receipt.json"])
    _check(agreement["primary"]==SOURCES["source/Receipt.json"],"independent receipt mismatch")
    for key in ("Accounts","Sales","Reviews"):
        _check(receipt["files"][key+".csv"]==SOURCES["source/"+key+".csv"] and
               receipt["sizes"][key]==agreement[key.lower()],"unmatched archive digest")
    table = DictReader(StringIO(source["source/Accounts.csv"].decode("utf8")),strict=True)
    _check(set(table.fieldnames)==FIELDS and len(table.fieldnames)==len(FIELDS),"unexpected headings")
    rows = [r for r in table if _selected(r)]
    _check(len(rows)==8,"daily case count")
    return rows


def assess():
    rows=selected()
    scores = {w:counts([r for r in rows if r["window"]==w]) for w in WINDOWS}
    details={}
    with localcontext() as ctx:
        ctx.prec=100
        for r in rows:
            key="|".join(r[k] for k in ("window","signal","micro"))
            details[key] = dict(cash=r["cash"],passive=r["passive"],no_best=r["no_best"],
                no_asset=r["no_asset"],sales=int(r["sales"]),top=r["top"],stops=int(r["stops"]),
                gross=r["gross"],cost=r["cost"],net=format(D(r["cash"])-8,"f"),
                best_sale=format(D(r["cash"])-D(r["no_best"]),"f"),
                best_coin=format(D(r["cash"])-D(r["no_asset"]),"f"),
                net_without_best_sale=format(D(r["no_best"])-8,"f"),
                net_without_best_coin=format(D(r["no_asset"])-8,"f"),
                missing=int(r["missing"]),unresolved=int(r["unresolved"]))
    return scores,dict(sorted(details.items()))


def breakdown():
    """Explain relative full-period results without reranking or replacing any sales."""
    daily = {(r["signal"],r["micro"]):r for r in selected() if r["window"]=="full"}
    checks = run_pins()
    results = {}
    with localcontext() as ctx:
        ctx.prec = 100
        for n in (25,27,29,31,35,37):
            name = f"ideas/round{n}/Accounts.csv"
            data = (BASE/name).read_bytes()
            _check(sha256(data).hexdigest()==checks[name],"historical comparison changed")
            seen = set()
            for r in DictReader(StringIO(data.decode("utf8")),strict=True):
                if r["window"] != "full":
                    continue
                pair = r["feed"],r["micro"]
                _check(pair in MATCHES and pair not in seen,"unmatched comparison")
                seen.add(pair)
                original = daily[pair]
                _check(r["control"]==original["cash"] and r["passive"]==original["passive"],
                       "control mismatch")
                _check(r["missing"]==r["unresolved"]==r["outstanding_debit"]=="0" and not r["problem"],
                       "unsettled comparison")
                gaps = {k:D(original[k])-D(r[k]) for k in ("cash","gross","cost","no_zec")}
                zec = (D(original["cash"])-D(original["no_zec"]))-(D(r["cash"])-D(r["no_zec"]))
                _check(gaps["cash"]==gaps["gross"]-gaps["cost"]==zec+gaps["no_zec"],
                       "difference decomposition mismatch")
                results["|".join((str(n),*pair))] = dict(net=gaps["cash"],gross=gaps["gross"],
                    costs=gaps["cost"],zec=zec,others=gaps["no_zec"])
            _check(seen==MATCHES,"incomplete comparison")
    fields=("net","gross","costs","zec","others")
    return dict(scope="Daily minus alternative, full cases only. Fixed recorded sales. No new trades.",
                daily_higher={k:sum(row[k]>0 for row in results.values()) for k in fields},
                ties={k:sum(row[k]==0 for row in results.values()) for k in fields},
                closest=min(results,key=lambda key:abs(results[key]["net"])),
                differences={k:{f:format(v,"f") for f,v in row.items()} for k,row in sorted(results.items())})


def run_pins():
    raw = (BASE/"evidence/round39/Tests.json").read_bytes()
    _check(sha256(raw).hexdigest()=="9c613e9a114626fe56c25a08e479566e34ff5f0e8dbcc80c2c35533bbe3624ae",
           "comparison source mismatch")
    return json.loads(raw)["retained_inputs"]
