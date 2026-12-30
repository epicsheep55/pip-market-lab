"""PIP-400 only. Account reconciliation against three published summaries, no replay."""
import csv
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
BASE = "work/pip-lab-v1/progress50/costs/round51/"
SOURCES = {
    BASE+"Review.md":"2e13d694f66c257c8fe4d2bd264ddb0ccf87c6f36d5c6b32a84468900bb5b3ec",
    BASE+"Release.json":"1a85be6d56c9410f69603f4da1861591fbdfef46bcc93e06aa5428558b328de6",
    BASE+"Accounts.csv":"6e622a55b4fde790c944b8ff9fe52447d894fac09975a9a515a3a394f7d7202a",
}
PAGE = "38504e8bc0328dea0d68b115846da6514d88b9b169510eaec0751b3987f8c109"
CASES = tuple(product(("full","restart"), ("kucoin","binance")))
CHARGES = (0,200,600,30000)


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _read(name):
    path = ROOT / (BASE+name)
    _require(path.resolve() == path, "Unexpected source path")
    data = path.read_bytes()
    _require(sha256(data).hexdigest() == SOURCES[BASE+name], "Review changed PIP-400 evidence")
    return data.decode("utf-8")


def _accounts(text):
    rows = {}
    for r in csv.DictReader(StringIO(text),strict=True):
        key = r["window"],r["feed"],int(r["micro"])
        _require(key[:2] in CASES and key[2] in CHARGES and key not in rows, "Missing or duplicate cell")
        for k in "reviews blank busy late assessed refused_close refused_open sales stops below_floor".split():
            _require(r[k].isascii() and r[k].isdigit(), "Invalid count")
            r[k] = int(r[k])
        for k in "cash gross cost fixed other_cost best_net coin_net no_best no_asset remaining_cash outstanding_debit min_possible_debit".split():
            r[k] = D(r[k])
            _require(r[k].is_finite(), "Incomplete amount")
        fee = D(key[2])/1_000_000
        _require(r["reviews"] == sum(r[k] for k in ("blank","busy","late","assessed"))
                 and r["assessed"] == r["refused_close"] + r["refused_open"] + r["sales"], "Broken denominator")
        _require(r["missing"] == r["unresolved"] == "0" and not r["problem"]
                 and r["outstanding_debit"] == 0 and r["remaining_cash"] == r["cash"], "Unresolved case")
        _require(r["fixed"] == 2*fee*r["sales"] and r["min_possible_debit"] == D(".42")*D("1.001")+fee,
                 "Wrong fixed fee or entry floor")
        _require(r["cost"] == r["fixed"] + r["other_cost"] and r["cash"] == 8+r["gross"]-r["cost"],
                 "Unbalanced costs")
        _require(r["no_best"] == r["cash"]-r["best_net"] and r["best_net"] >= 0
                 and r["no_asset"] == r["cash"]-r["coin_net"] and r["coin_net"] >= 0
                 and bool(r["top"]) == (r["coin_net"] > 0), "Invalid separate removals")
        rows[key] = r
    _require(len(rows)==16, "Incomplete grid")
    return rows


def _totals(rows, release):
    _require(release["task"]=="PIP-400" and release["review"] == SOURCES[BASE+"Review.md"]
             and release["files"]["Accounts.csv"] == SOURCES[BASE+"Accounts.csv"], "Detached release")
    _require(release["historical_only"] is True and release["fresh_trades"] == 0
             and release["live_authority"] is False, "Unexpected advancement or authority")
    controls = [r for key,r in rows.items() if key[2] in (0,200)]
    counts = {k:sum(r[k] for r in controls) for k in ("reviews","sales")}
    counts.update(accounts=len(controls), bought=counts["sales"], caps=sum(r["assessed"] for r in controls),
                  close=sum(r["refused_close"] for r in controls), open=sum(r["refused_open"] for r in controls))
    counts["forced"] = counts["reviews"]-counts["caps"]
    _require(counts==release["controls"], "Control count mismatch")
    complete = dict(accounts=len(rows), reviews=sum(r["reviews"] for r in rows.values()),
                    sales=sum(r["sales"] for r in rows.values()),stops=sum(r["stops"] for r in rows.values()))
    _require(all(release["independent"][k]==v for k,v in complete.items())
             and all(release["rows"][k.title()]==complete[k] for k in ("accounts","reviews","sales")),
             "Release counts differ")
    return counts, complete


def _tables(review, rows):
    published = [line.strip("|").split("|") for line in review.splitlines()
                 if line.startswith(("| Full ","| Restart "))]
    _require(len(published)==8, "Missing stress table")
    small_zero = small_control = lost = gained = 0
    for ix,c in enumerate(CASES):
        zero, control, main, severe = (rows[c+(fee,)] for fee in CHARGES)
        first = [v.strip() for v in published[ix]]
        second = [v.strip() for v in published[ix+4]]
        expected = c[0].title()+" "+("KuCoin" if c[1]=="kucoin" else "Binance")
        _require(first[0]==second[0]==expected, "Wrong comparison")
        _require(int(first[1])==zero["sales"]==control["sales"]==main["sales"]
                 and int(second[1])==severe["sales"], "Sales mismatch")
        _require(first[3:]==[f"${x:.5f}" for x in (zero["cash"],control["cash"],main["cash"],
                                                       main["no_best"],main["no_asset"])]
                 and second[4:]==[f"${severe[k]:.5f}" for k in ("cash","no_best","no_asset")],
                 "Rounded cash mismatch")
        a,b = map(int, first[2].split("/"))
        kept,smaller = map(int, second[2].split("/"))
        new,removed = map(int, second[3].split("/"))
        _require(0<=a<=main["sales"] and 0<=b<=main["sales"] and 0<=smaller<=kept
                 and kept+new==severe["sales"] and kept+removed==zero["sales"], "Comparison denominator")
        small_zero += a
        small_control += b
        lost += removed
        gained += new
        _require(main["top"]==("ZEC" if c[0]=="full" else "XRP") and main["cash"]>8>main["no_asset"]
                 and severe["cash"]<8 and severe["no_asset"]==severe["cash"], "Stress conclusion")
        _require((severe["cash"] < severe["min_possible_debit"]*10) == (severe["below_floor"]>0)
                 == (c[0]=="full"), "Absolute purchase floor mismatch")
    _require((small_zero,small_control,lost,gained)==(105,102,177,12), "Published comparison totals")
    _require("0.06¢ per side" in review and "3¢ each way" in review and "45.042¢" in review
             and "$4.5042" in review and "0.71¢" in review, "Check denomination wording")
    _require((rows["restart","binance",600]["cash"]-8)*100 == D("0.7062451639000"), "Restart amount")
    return dict(smaller_vs_0=small_zero,smaller_vs_200=small_control,lost_at_30000=lost,added_at_30000=gained)


def proof(model, html):
    """Only the separate historical stress is assessed. This does not change any page count."""
    with localcontext() as ctx:
        ctx.prec = 50
        rows = _accounts(_read("Accounts.csv"))
        controls, counts = _totals(rows, json.loads(_read("Release.json")))
        published = _tables(_read("Review.md"),rows)
        by_fee = {str(m):sum(rows[c+(m,)]["sales"] for c in CASES) for m in CHARGES}
    mentions = ("PIP-400", "costs/round51/", "0.06¢ per side", "105 of 339")
    linked = any(s in html or s in json.dumps(model,ensure_ascii=False) for s in mentions)
    issues = ["Review the new PIP-400 reference separately before changing any progress count."] if linked else []
    return dict(result="PIP-400 is a separate historical cost stress. At 0.06¢ per side each account gained before removal and fell below $8 without its strongest coin. At 3¢ per side all four lost.",
                issues=issues, referenced=linked, controls=controls, accounts=counts, sales_by_micro_usd_per_side=by_fee,
                review_table=published, fresh_trades=0, live_authority=False,
                limit="The tables reconcile. Individual resized quantities and matched dates cannot be independently checked from aggregate accounts.")
