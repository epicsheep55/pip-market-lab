"""Read-only synthetic comparison with the preserved initial screen and its revision."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
BASE = HERE / "initial.py"
if sha256(BASE.read_bytes()).hexdigest() != "6e67ae481fbe62fed201e871c2b34aca16079eb97bb563c1ab6cecf6ce112ea0":
    raise ValueError("First harness changed")
base = run_path(str(BASE))
row, require, identity = (base[key] for key in ("row", "require", "identity"))
DAY = base["DAY"]
INITIAL_SCREEN = "2967516353084be4f883f7d03aa0d50aa50592b233a04f03e9e50acea6a0f738"
REVISED_SCREEN = "14110da568ccb91fcb25ba35bcc34d7da4461e1b6d3b24480d717a4ded7a0b83"


def boundaries(screen):
    rows = [row("A"), row("B"), row("C")]
    invalid = dict(bad_prior=row("A", prior="3", prior_currency="JPY"),
                   bad_unit=row("D", price_unit="cents", prior_price_unit="cents"))
    return {key: screen(rows + [r], asof=DAY)["summary"] for key,r in invalid.items()}


def original():
    path = HERE.parent / "first/screen.py"
    require(sha256(path.read_bytes()).hexdigest() == INITIAL_SCREEN, "first screen")
    screen = run_path(str(path))["screen"]
    result = dict(contract=base["CONTRACT"],screen=INITIAL_SCREEN,results=base["attack"](screen),
                  boundaries=boundaries(screen))
    require(json.loads((HERE / "Initial.json").read_bytes())==result, "first evidence")
    return result


def scenarios():
    controls=[row("A",sector=None),row("B",sector="Services"),row("C",sector="Materials")]
    wrong=[
        row("D",prior_country="IL"),row("E",unit="major",prior_unit="minor"),
        row("F",price_unit="major",prior_price_unit="cents"),
        row("G",series="adjusted",prior_series="unadjusted"),
        row("H",share_class="A",prior_share_class="B"),
        row("I",prior_kind="preferred"),row("J",prior_isin="US0000000001"),
        row("K",isin="US0000000001",prior_isin="US0000000002"),
        row("L",prior_source=None),row("M",prior_country=None)]
    yield "prior_metadata", controls+wrong, controls
    mixed=[
        row("A",price_kind="holding",price="1000",sector="Materials"),
        row("B",price_kind="delayed",price="0.01",sector="Services"),
        row("C",price_kind="reference",price="7",sector=None),
        row("D",asof="2024-03-02",prior_asof=DAY,sector=None),
        row("E",asof=None,prior_asof=None,sector=None),
        row("F",asof="2024-02-28",prior_asof="2024-02-27",sector=None)]
    yield "timeline",controls+mixed,controls
    duplicate = dict(controls[0],source="aduplicate",sector="Services")
    yield "sector_duplicate", controls+[duplicate,deepcopy(duplicate)],controls
    bad = dict(controls[0],prior="3",prior_currency="JPY")
    yield "incompatible_prior",controls+[bad],controls
    yield "conflicting_current",controls+[dict(bad,price="130")],controls[1:]
    yield "minor_units",controls+[row("D",price_unit="cents",prior_price_unit="cents")],controls
    for country, venue, iso, small in (("GB","XLON","GBP","GBp"), ("IL","XTAE","ILS","agorot")):
        valid = [dict(x, country=country, venue=venue, currency=iso, unit="major_per_share",
                      prior_unit="major_per_share", price_unit=iso, prior_price_unit=iso,
                      raw_price_unit=small) for x in controls]
        invalid = [dict(valid[0],symbol="D",unit=small,prior_unit=small),
                   dict(valid[0],symbol="E",price_unit=small,prior_price_unit=small),
                   dict(valid[0],symbol="F",unit=None,prior_unit=None),
                   dict(valid[0],symbol="G",price_unit=None,prior_price_unit=None),
                   dict(valid[0],symbol="H",price_unit="USD",prior_price_unit="USD")]
        yield "local_units_"+country,valid+invalid,valid
    clash=[row("D",share_class="A"),row("D",share_class="B")]
    yield "same_ticker_class_clash",controls+clash,controls


def canonical(value):
    return json.dumps(value,sort_keys=True,allow_nan=False)


def attack(screen):
    result=base["attack"](screen)
    for name, rows, members in scenarios():
        expected=base["independent"](members)
        ranked={k for k,v in expected.items() if v[1] is not None}
        original_rows=Counter(map(canonical,rows))
        reference=None
        trials=0
        for ordered in base["permutations"](rows):
            report=screen(ordered,asof=DAY)
            rendered=canonical(report)
            if reference is None:
                reference=rendered
            require(rendered==reference,(name,"unstable report"))
            items=report["items"]
            raw=Counter(canonical({k:v for k,v in r.items() if k!="diagnostic"}) for r in items)
            require(raw==original_rows,(name,"changed or omitted data"))
            watch=report["watchlist"]
            require(len(watch)==len(ranked) and {identity(r) for r in watch}==ranked,(name,"membership"))
            require(report["summary"]["comparable"]==len(members),(name,"coverage"))
            for x in items:
                d=x["diagnostic"]
                if d["reasons"]:
                    require(d["rank"] is None,(name,"held rank"))
                if name=="timeline" and identity(x) not in ranked:
                    code={"D":"future","E":"date_missing","F":"older"}[x["symbol"]]
                    require(code in d["reasons"] and d["return_pct"] is None,(name,code))
                if x["price_kind"]!="close":
                    require("not_close" in d["reasons"] and d["return_pct"] is None,(name,"type"))
                if name.startswith("local_units_") and identity(x) not in ranked:
                    require("unit_unconfirmed" in d["reasons"] and d["return_pct"] is None,(name,"unit"))
            for sector in report["sectors"]:
                matching=[r for r in rows if r["sector"]==sector["sector"]]
                require(sector["rows"]==len(matching) and
                        sector["listings"]==len({identity(x) for x in matching}),(name,"sector counts"))
                require(sector["ranked"]==sum(x["sector"]==sector["sector"] for x in watch),
                        (name,"sector attributed twice"))
            require(sum(t["rows"] for t in report["sectors"])==len(rows),(name,"sector omission"))
            require(sum(t["ranked"] for t in report["sectors"])==len(ranked),(name,"sector rank omission"))
            trials+=1
        result["cases"][name]=[len(rows),len(ranked),trials]
        result["calls"]+=trials
    return result


def check():
    path=HERE.parent / "screen.py"
    require(sha256(path.read_bytes()).hexdigest()==REVISED_SCREEN,"changed revision")
    require(sha256((HERE.parents[1]/"Contract.md").read_bytes()).hexdigest()==base["CONTRACT"],
            "changed contract")
    first=original()
    screen=run_path(str(path))["screen"]
    return dict(contract=base["CONTRACT"],screen=sha256(path.read_bytes()).hexdigest(),
                first_screen=INITIAL_SCREEN,first_boundaries=first["boundaries"],
                revised_boundaries=boundaries(screen),results=attack(screen))


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True,indent=2))
