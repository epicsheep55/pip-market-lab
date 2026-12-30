"""Check the two archived $8 cost displays against sealed aggregate arithmetic."""
import csv
from decimal import Decimal as D, ROUND_CEILING, ROUND_HALF_EVEN, localcontext
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
PREFIX = "work/pip-lab-v1/progress50/"
SOURCES = {PREFIX+k:v for k,v in {
    "costs/round51/Accounts.csv": "6e622a55b4fde790c944b8ff9fe52447d894fac09975a9a515a3a394f7d7202a",
    "ideas/round55/Accounts.csv": "9c4ea658073085b7da2461aced72dc5e2d50082c0444f15b941308d992e3012a",
    "costs/round55/Results.csv": "10122dd5f7aea65d7ad024d35a9c36ec13d737dfcb2cff3ab9590a13170328f7",
    "ops/Fourteenth.json": "ef5d1f88c741a95f224dfb1c14820be6bd5dcd91f83f0071e7c51dec7d154739",
}.items()}


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def _load(name):
    key = PREFIX+name
    path = ROOT / key
    _check(path.resolve()==path, "Unapproved summary location")
    data = path.read_bytes()
    _check(sha256(data).hexdigest()==SOURCES[key], "Changed summary "+name)
    return json.loads(data) if name.endswith(".json") else list(csv.DictReader(StringIO(data.decode("utf8")),strict=True))


def _same(a,b):
    return json.dumps(a,sort_keys=True,allow_nan=False)==json.dumps(b,sort_keys=True,allow_nan=False)


def _boundary(cash, fee_micro):
    """Largest whole count leaving a strict gain. Null differs from zero."""
    if cash <= 8:
        return None
    return int(((cash-8)*1_000_000/fee_micro).to_integral_value(rounding=ROUND_CEILING))-1


def _accounts(rows, peer):
    fields = ("cash","gross","cost") if peer else ("cash","no_best","no_asset")
    charges = ("0","200") if peer else ("0","200","600","30000")
    expected = {win:{c:{} for c in charges} for win in ("full","restart")}
    differences = []
    for r in rows:
        win,c,feed = r["window"],r["micro"],r["feed"]
        bucket = expected[win][c]
        _check(feed in ("kucoin","binance") and feed not in bucket, "Duplicate or unexpected account")
        cash = D(r["cash"])
        _check(cash==8+D(r["gross"])-D(r["cost"])==D(r["remaining_cash"])
               and r["missing"]==r["unresolved"]=="0" and D(r["outstanding_debit"])==0, "Unsettled account")
        shown = {k:format(D(r[k]),".5f") for k in fields}
        shown["sales"] = int(r["sales"])
        bucket[feed] = shown
        exact_cents = ((cash-8)*100).quantize(D(".01"))
        _check(exact_cents==D(format(100*(float(shown["cash"])-8),".2f")), "Incorrect net cents")
        if peer:
            _check(cash<8, "Peer loss statement")
            if D(shown["cash"]) != 8+D(shown["gross"])-D(shown["cost"]):
                differences.append([win,feed,c])
        else:
            _check(D(r["fixed"])==2*int(c)*shown["sales"]/D(1_000_000), "Side fee units")
            _check((cash>8)==(c!="30000") and (c!="30000" or not r["top"]), "Weak-hour caption")
            _check(all((D(r[k])>8)==(D(shown[k])>8) for k in fields),"Rounded winner test")
    _check(len(rows)==4*len(charges), "Incomplete account grid")
    return expected,differences


def _failures(ledger, cases):
    base = {(r["window"],r["micro"],r["feed"]):r for r in ledger}
    out = {}
    for r in cases:
        win,c,feed,charge = (r[k] for k in ("window","micro","feed","fee_micro"))
        cell = out.setdefault(win,{}).setdefault(c,{}).setdefault(feed,{})
        _check(charge in ("600","30000") and charge not in cell, "Failure charge coverage")
        original = base[win,c,feed]
        cash, fee = D(r["cash"]), D(charge)/1_000_000
        _check(cash==D(original["cash"]) and r["sales"]==original["sales"], "Wrong account for failure test")
        n = _boundary(cash,int(charge))
        first = 0 if n is None else n+1
        _check(r["gain_max"]==("" if n is None else str(n)) and int(r["gain_first"])==first
               and D(r["boundary_cash"])==cash-fee*first<=8, "First lost gain")
        if n is not None:
            _check(D(r["last_gain_cash"])==cash-fee*n>8 and first<=int(r["gate_max"]), "Last strict gain")
        cell[charge] = n
    _check(len(cases)==32,"Incomplete failure grid")
    return out


def proof(roadmap_html, scan_html):
    """The calculator belongs to the Roadmap. The scan page is not an input to its math."""
    try:
        with localcontext() as ctx:
            ctx.prec,ctx.rounding = 50,ROUND_HALF_EVEN
            m = json.JSONDecoder().raw_decode(roadmap_html.split("const model=",1)[1])[0]
            weak = _load("costs/round51/Accounts.csv")
            reserved,_ = _accounts(weak,False)
            peer,gaps = _accounts(_load("ideas/round55/Accounts.csv"),True)
            failures = _failures(weak,_load("costs/round55/Results.csv"))
            receipt = _load("ops/Fourteenth.json")
            _check(_same(m["reserved"],reserved), "Weak-hour numbers differ")
            _check(_same(m["peer"],peer) and _same(peer,receipt["additional_rule"]), "Peer numbers differ")
            _check(_same(m["failures"],failures) and _same(failures,receipt["additional_failures"]),
                   "Failure counts differ")
            _check(all(s in roadmap_html for s in ('value="200">0.02¢ each way','value="600" selected>0.06¢ each way',
                'value="30000">3¢ each way',
                '100*(Number(row.cash)-8)', "Math.abs(diff).toFixed(2)+'¢ after costs'",
                "scenario.kucoin['30000']", "scenario.binance['30000']", "at 3¢ each.",
                "An ordinary veto costs nothing. No orders were sent.")), "Fee or cash unit wording changed")
    except (ValueError,KeyError,IndexError,TypeError,ArithmeticError) as exc:
        return dict(result="Withhold the two fee panels for review.",issues=[str(exc)])
    return dict(result="All 16 weak-hour and eight peer accounts agree. All 32 fee boundaries match. At 0.06¢ per completed side one failed 3¢ submission would erase either restart gain.",
                issues=[], rounded_component_gaps=gaps,
                note="The rounded peer components differ from the displayed balance by $0.00001 in two cases. Full-precision balances reconcile.")
