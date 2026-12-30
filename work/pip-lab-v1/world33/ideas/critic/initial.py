"""Synthetic normalized-listing challenges. No adapters or observed rows."""
from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import re
from runpy import run_path

HERE = Path(__file__).resolve().parent
CONTRACT = "6f22667d3ff60890aed4536e9db1728a0eeda68e2ebf02fcf5fbf519906034c3"


def row(symbol="TEST.A", **changes):
    fixture = dict(source="synthetic", country="US", venue="XNAS", symbol=symbol,
                   name="Fictitious sample", kind="common", isin=None,
                   issuer_id="synthetic:1", sector="Industrials",
                   asof="2024-03-01", prior_asof="2024-02-29", currency="USD",
                   price="102.000", prior="100", price_kind="close", volume=15000)
    return dict(fixture, **changes)


def change(r):
    return Fraction(r["price"]) / Fraction(r["prior"]) - 1


def permutations(rows):
    yield deepcopy(rows)
    yield deepcopy(rows[::-1])
    rng = Random(528)
    for _ in range(7):
        other = deepcopy(rows)
        rng.shuffle(other)
        yield other


def require(ok, reason):
    if not ok:
        raise AssertionError(reason)


DAY = "2024-03-01"


def identity(r):
    return r["country"], r["venue"], r["symbol"]


def cohort(r):
    return r["country"], r["venue"], r["currency"], r["asof"], r["prior_asof"]


def independent(members):
    # Members are fixed explicitly by the fixtures. Their eligibility is not
    # inferred from any of the screen's flags.
    out = {}
    for r in members:
        values = sorted(change(q) for q in members if cohort(q) == cohort(r))
        n = len(values)
        center = (values[(n-1)//2] + values[n//2]) / 2
        distance = abs(change(r)-center)
        rank = 1+sum(abs(v-center)>distance for v in values) if n>=3 else None
        out[identity(r)] = (n-1, rank, change(r)*100)
    require(len(out)==len(members), "invalid fixture")
    return out


def attacks():
    # Positive calibration includes a real leap date in strictly synthetic data.
    core = [row("TEST.A", price="98", sector=None), row("TEST.B",price="100"),
            row("TEST.C",price="102",kind="reit",issuer_id="synthetic:2")]
    yield "tied_classes", core, core
    # For four values, distances from the midpoint differ from distances
    # from either middle observation alone.
    even = [row(f"EV{i}",price=p) for i,p in enumerate(("95","99","103","105"))]
    yield "even_median", even, even
    subtle = [row(f"F{i}",price=p) for i,p in enumerate(
        ("99.999999999","100.000000000","100.000000002"))]
    yield "unrounded_ranks", subtle, subtle
    fractional = [row(f"R{i}",price=p,prior="7") for i,p in enumerate(("6","7","8"))]
    yield "rational", fractional, fractional
    ready = dict(prior_currency="USD",prior_source="synthetic",prior_venue="XNAS",
                 prior_price_kind="close")
    explicit=[dict(r,**ready,prior_symbol=r["symbol"]) for r in core]
    yield "explicit_same_series", explicit, explicit
    venue = [dict(r,venue="XNYS",kind="adr") for r in core]
    israeli = [dict(r,country="IL",venue="XTAE",currency="ILS",price=p)
               for r,p in zip(core,("103","101","94"))]
    older=[row(f"W{i}",prior_asof="2024-02-23",price=p)
           for i,p in enumerate(("101","103","110"))]
    smaller=[row("P",currency="EUR"),row("Q",currency="EUR"),
             row("U",prior_asof="2024-02-27")]
    split = core+venue+israeli+older+smaller
    yield "isolated_cohorts", split, split
    yield "insufficient", core[:2]+[deepcopy(core[0])], core[:2]
    yield "duplicates", core+[deepcopy(core[0]),dict(core[0],source="alternate",
                                                 price="98.0000",prior="100.00")], core
    yield "irrelevant_duplicate", core+[dict(core[0],price_kind="holding",price="777"),
                                         dict(core[0],asof="2024-03-02",price="1000")], core
    for field, value in (
        ("price","103"), ("prior","105"), ("prior_asof","2024-02-28"),
        ("currency","ILS"), ("kind","adr"), ("isin","US0000000002")):
        x=row("BAD",isin="US0000000001")
        y=dict(x,source="alternate",**{field:value})
        yield "conflict_"+field, core+[x,y], core
    invalid = []
    for key, values in (
        ("asof", (None,"2024-02-29","2024-03-02","20240301","2024-3-1")),
        ("prior_asof", (None,DAY,"2024-03-02","2024-02-22","2024-02-30","20240229")),
        ("price_kind", ("delayed","holding","reference","none")),
        ("kind", ("fund","preferred","other","unknown")),
        ("price", (None,"0","-5","1e2","NaN",100)),
        ("prior", (None,"0","-1","Infinity"," 100",True)),
        ("prior_price_kind", ("holding","delayed")),
        ("prior_currency", ("ILS","ILA")),
        ("prior_symbol", ("TEST.B",)),
        ("prior_source", ("alternate",)),
        ("prior_venue", ("XNYS",))):
        for v in values:
            invalid.append(row(f"N{len(invalid):02}", **{key:v}))
    yield "unsupported", core+invalid, core
    yield "no_rows", [], []


def attack(screen):
    counts = {}
    for label, rows, members in attacks():
        expected = independent(members)
        ranked = {k for k,v in expected.items() if v[1] is not None}
        rendered = None
        trials = 0
        for data in permutations(rows):
            result = screen(data,asof=DAY)
            require(result["asof"]==DAY and len(result["items"])==len(rows), (label,"retention"))
            serialized = json.dumps(result,sort_keys=True,allow_nan=False)
            if rendered is None:
                rendered = serialized
            require(serialized==rendered, (label,"order",trials))
            watch = result["watchlist"]
            actual = {identity(r) for r in watch}
            require(actual==ranked and len(watch)==len(ranked),
                    (label,"wrong list",sorted(actual-ranked),sorted(ranked-actual)))
            for r in watch:
                key=identity(r)
                peers, rank, pct = expected[key]
                d = r["diagnostic"]
                require(type(d["rank"]) is int and type(d["peer_count"]) is int
                        and (d["rank"],d["peer_count"])==(rank,peers), (label,key,d))
                require(re.fullmatch(r"-?[0-9]+\.[0-9]{8}",d["return_pct"]) and
                        abs(Fraction(d["return_pct"])-pct)<=Fraction(1,200_000_000), (label,key,pct))
                if key == ("US","XNAS","TEST.A"):
                    require(r["sector"] is None, (label,"sector invented"))
            for r in result["items"]:
                d=r["diagnostic"]
                require(isinstance(d["reasons"],list), (label,"missing causes"))
                if identity(r) not in ranked:
                    require(d["rank"] is None, (label,"unqualified rank",identity(r)))
                if label == "isolated_cohorts":
                    require(d["peer_count"]==expected[identity(r)][0], (label,"isolated",identity(r)))
                if label == "unsupported" and identity(r) not in ranked:
                    require(d["reasons"], (label,"unexplained rejection",r["symbol"]))
            trials+=1
        counts[label] = [len(rows),len(ranked),trials]
    return dict(synthetic=True,columns=["rows","ranked_unique","orders"],cases=counts,
                calls=sum(row[2] for row in counts.values()))


def check():
    path = HERE.parent / "screen.py"
    require(sha256((HERE.parents[1]/"Contract.md").read_bytes()).hexdigest()==CONTRACT,
            "contract changed")
    digest = sha256(path.read_bytes()).hexdigest()
    screen = run_path(str(path))["screen"]
    return dict(contract=CONTRACT, screen=digest, results=attack(screen))


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True,indent=2))
