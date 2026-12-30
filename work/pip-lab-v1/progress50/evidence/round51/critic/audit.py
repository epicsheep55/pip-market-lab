"""Reader checks on the pinned ten-rule page. Use published summaries only."""
from collections import defaultdict
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
PREFIX = "work/pip-lab-v1/progress50/"
PAGE = "38504e8bc0328dea0d68b115846da6514d88b9b169510eaec0751b3987f8c109"
SOURCES = {PREFIX + k:v for k,v in {
    "ops/Eleventh.json":"d7e0ba85ccd2f012c28afc1df33abfdd38bd67e60cf4a7ab86e8bc35601b955a",
    "ops/Eleventh.md":"cdab59cc4e4d3a91bddbdc03342a4336166a61c4030cbcb6649e331b0129ae5e",
    "ops/Tenth.md":"3685e0e4eec9c4abcbd766b213412616403154fe72ffe676636508357d61cf7c",
    "ideas/round47/Accounts.csv":"d3da2a1e828f38492ec720f936d6cf9aab210b0e8a2243e4ac1ee913d9c7b152",
    "ideas/round47/Review.md":"e88ef621ca7d195bd1f51957ec5d086364c8414a1e86664157eef9f59063f3f2",
    "costs/round45/Cases.csv":"e5a1409ec55cb0ea301b7fb9acdc6b8d74a46f7fa3300ee0cabf51002af162f0",
    "costs/round45/Review.md":"cac8ab9857f28f7ddc2df9c7109481c167173302381dbb5789c1f509c29e6d77",
    "robustness/round47/Blocks.csv":"9b39452c3be68f31a54551426d205113c8500a81df902fe77bdfc83500de89e8",
}.items()}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def source(name):
    path = PREFIX + name
    data = (ROOT/path).read_bytes()
    require(sha256(data).hexdigest()==SOURCES[path],"Changed static summary " + name)
    return data.decode("utf-8-sig")


def records(name):
    return csv.DictReader(StringIO(source(name)))


def canonical(obj):
    return json.dumps(obj,sort_keys=True,allow_nan=False)


def check_periods(model,summary):
    gains = defaultdict(list)
    by_start = {}
    opposite = 0
    for r in records("robustness/round47/Blocks.csv"):
        rule, index = r["rule"].removeprefix("r"), r["block"]
        k = (rule,r["feed"],r["micro"],index)
        require(k not in by_start, "Duplicate period")
        net = D(r["net"])
        free = D(r["free_change"])
        require(D(r["settled_close"])-D(r["settled_open"])==net,"Sale settlement")
        require(D(r["free_close"])-D(r["free_open"])==free,"Spendable cash")
        require(net+D(r["outstanding_in"])-D(r["outstanding_out"])==free,"Open purchase reconciliation")
        if index != "R":
            opposite += int(net * free < 0)
        by_start[k] = net
        gains[rule,index].append(net)
    require(len(by_start)==180 and opposite==37,"Earlier nine-rule coverage")
    for label,data in summary["new_rule"].items():
        w,feed,micro = label.split("|")
        blocks = "ABCD" if w=="full" else "R"
        values = list(map(D,data["blocks"]))
        require(sum(values)+8==D(data["cash"]),"New rule cash from settlement periods")
        for index,net in zip(blocks,values,strict=True):
            by_start["47",feed,micro,index] = net
            gains["47",index].append(net)
    for index in "ABCDR":
        gains["0",index] = [v for (*_,period),v in by_start.items() if period==index]
    for rule,windows in model["periods"].items():
        for w,series in windows.items():
            blocks = "ABCD" if w=="full" else "R"
            for index,bar in zip(blocks,series["bars"],strict=True):
                amounts = gains[rule,index]
                require(len(amounts)==bar["total"] and sum(a>0 for a in amounts)==bar["gain"]
                        and sum(a<0 for a in amounts)==bar["loss"],"Incorrect period tally")
                require(min(amounts)==D(bar["minimum"]) and max(amounts)==D(bar["maximum"]),"Period range")
            if w=="full":
                require(series["always"]==0,"No account profitable in all four blocks")
            else:
                require(series["always"]==series["bars"][0]["gain"],"One reset block only")
    for rule,source_id,cost,b in by_start:
        if b=="D":
            require(not all(by_start[rule,source_id,cost,i]>0 for i in "ABCD"),"Unexpected four-block winner")
    matching = sum(by_start[r,f,m,"D"]==x for (r,f,m,b),x in by_start.items() if b=="R")
    return opposite,matching


def proof(model, html):
    summary = json.loads(source("ops/Eleventh.json"))
    require(summary["live_authority"] is False and summary["step_credit"]==summary["verified_trades"]==0,
            "Historical data credited")
    require(canonical(model["history"])==canonical(summary["stats"]),"Account scores changed")
    require(canonical(model["cross"])==canonical(summary["detail"]),"Omission scores changed")
    require(set(model["periods"])==set(model["history"]) and len(model["history"])==11,"Incomplete selectors")
    opposite,matching = check_periods(model,summary)
    require("All 96 sales in these four variants are also in the full histories." in source("ops/Eleventh.md"),
            "Matched-history limitation absent")
    require("Every one of the 96 restart purchases repeats a full-period purchase." in source("ideas/round47/Review.md"),
            "Restart overlap unsupported")
    require("Daily led all 32 matched full-period comparisons by ending cash." in source("ops/Tenth.md"),
            "Unverified previous daily ranking")
    require("including adverse prices and tick rounding" in source("costs/round45/Review.md"),
            "Unclear no-cost convention")
    free = defaultdict(list)
    for r in records("costs/round45/Cases.csv"):
        require(D(r["net_drop_no_fees"])<=8,"Fee-only scenario is a different question")
        free[r["rule"],r["window"]].append(D(r["net_drop_gross_cash"]))
    tenth = {}
    for r in records("ideas/round47/Accounts.csv"):
        w,f,c = r["window"],r["feed"],r["micro"]
        meta = summary["new_rule"]["|".join((w,f,c))]
        cash = D(r["cash"])
        require(cash==8+D(r["gross"])-D(r["cost"])==D(meta["cash"]),"Fees or cash changed")
        require(r["missing"]==r["unresolved"]=="0" and not r["problem"],"Incomplete account")
        require(int(r["sales"])==meta["sales"] and cash>8,"Tenth-rule account mismatch")
        require((w,f,c) not in tenth,"Duplicated account")
        tenth[w,f,c] = r
        free["47",w].append(D(meta["free_cash"]))
        if w=="restart":
            require(int(r["sales"])=={"kucoin":23,"binance":25}[f],"Restart replay count")
            require(meta["best_month"]=="2026-08" and meta["winner"]=="XRP" and
                    D(meta["without_month"])<8 and D(r["no_best"])<8,"Tenth restart dependence")
            require(D(meta["blocks"][0])==D(summary["new_rule"][f"full|{f}|{c}"]["blocks"][-1]),
                    "Restart differed from matched continuing case")
        else:
            require(D(r["control"])>cash and r["top"]=="ZEC","Full-history ranking")
            require((D(r["no_asset"])>8)==(f=="binance"),"Feed dependence")
    require(len(tenth)==8,"Eight tenth-rule accounts required")
    n_repeated = sum(int(r["sales"]) for (w,_,_),r in tenth.items() if w=="restart")
    require(n_repeated==96, "Replayed sale total")
    require(D(tenth["restart","kucoin","0"]["no_asset"])>8>D(tenth["restart","kucoin","200"]["no_asset"]),
            "Higher cost reverses the KuCoin result after removing XRP")
    for w in ("full","restart"):
        for f in ("kucoin","binance"):
            require(D(tenth[w,f,"200"]["cash"])<D(tenth[w,f,"0"]["cash"]),"Extra expense effect")
        free["0",w] = [v for (rule,period),values in free.items() if period==w and rule!="0" for v in values]
        for rule,scores in model["cross"].items():
            tests = scores[w]
            amounts = free[rule,w]
            require(sum(x>8 for x in amounts)==tests["free"] and len(amounts)==tests["n"]
                    and all(x!=8 for x in amounts),"No-cost comparison mismatch")
    require(model["steps"][3]["gone"]==model["funnel"]["paper"]["done"]==0,
            "Restart sales credited as fresh")
    require(model["steps"][1]["gone"]==0 and "No rule passed every check" in model["steps"][1]["observation"],
            "Selecting a winner is unsupported")
    require("All 96 sales" in model["steps"][3]["observation"] and "repeat sales" in model["steps"][3]["observation"],
            "Repetition warning missing")
    for guard in (
        "The two price feeds cover the same dates.", "The short period repeats dates from the long one.",
        "These percentages describe past cases and cannot predict profits.", "The extra charge is $0.0002 each way.",
        "The account carries over between periods.", "Started again with $8 on August 1.",
        "Historical order minimums are unverified.", "Daily led all 36 matched full-period comparisons by ending cash.",
        "All 96 sales already appear in the long history.", "Both used the same feed.",
        "This page cannot authorize or place a trade.",
    ):
        require(guard in html,"Missing reader qualification: " + guard)
    issues = []
    if "All 96 sales already appear" in html:
        issues.append("The four restarts replayed 23 KuCoin sales and 25 Binance sales at each of two cost settings. All 96 records repeat the longer study and add zero fresh trades.")
    if "Profits and losses by sale date." in html:
        issues.append("Each bar shows net gains on closed sales by exit date. Open purchases can move spendable cash in the opposite direction. Only the separate August 2026 restart resets cash to $8.")
    if "ahead with no trading costs" in html:
        issues.append("Remove the largest positive net coin contribution, if any. On the remaining trades, remove commissions, fixed charges, adverse price adjustments and tick rounding. This optimistic test goes beyond waiving fees.")
    if "latest four months" in model["steps"][4]["observation"]:
        issues.append("For the August–November 2026 restarts, none of 40 cases stayed above $8 after its largest net sale gain was removed.")
    return {"result":dict(replayed_records=n_repeated, fresh_trades=summary["verified_trades"],
            matched_last_block_results=matching, old_continuing_blocks=144,
            opposite_cash_directions=opposite, positive_all_four=model["periods"]["0"]["full"]["always"],
            free_after_coin_full=sum(x>8 for x in free["0","full"]),
            free_after_coin_restart=sum(x>8 for x in free["0","restart"])), "issues":issues}
