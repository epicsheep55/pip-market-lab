"""Review the pinned nine-rule warnings without reading trades or running the page."""
import csv
from decimal import Decimal as D
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[6]
PREFIX = "work/pip-lab-v1/progress50/"
SOURCES = {PREFIX + name: fingerprint for name,fingerprint in {
    "robustness/round43/Accounts.csv": "266f8c43d2672b35837031261fff1f23234c28863360550ed5d0aed499e77f2a",
    "robustness/round43/Review.md": "b0a053ab77000c9cd827377d03c0fb7af80965690dadc5e1cad704704b7d7210",
    "robustness/round44/Accounts.csv": "cefe40760bd6af93f6ca3e05c5468c70c3a5ba8e38452944764ef54c911e82a1",
    "ideas/round41/Accounts.csv": "d968852903bbf4b9ff9064261379e7fa4dc33144e556a1c6d6250304894a7d37",
    "ideas/round43/Accounts.csv": "7f2dde2ec7673b3551347b85bc39d185ed838e49726738db4da546078e784227",
    "ideas/round43/Review.md": "729915b1e681215f7fc98967dfacb627790ed4b549c6030dee3cb50eabb9f5f4",
    "evidence/round41/Review.md": "39b6afe01a6daf22b1a4bf574fd7df4a534a5ed639c256821092caa402ff9918",
    "ops/Ninth.json": "9a4ef0b4e93e197f31d48e90f6fd9f090d27238ed31a6a8afc474b982c3e4fa9",
    "ops/Ninth.md": "910ddd1c80134dc1ac5ad2b653d911d70d8424d2316ad588e7c84d12f245fdd8",
}.items()}
RULES = ("daily","25","27","29","31","35","37","41","43")


def require(test, why):
    if not test:
        raise ValueError(why)


def source(name):
    path = PREFIX + name
    data = (ROOT/path).read_bytes()
    require(sha256(data).hexdigest()==SOURCES[path], "Evidence changed: " + name)
    return data.decode("utf-8-sig")


def rows(name):
    return csv.DictReader(StringIO(source(name)))


def key(row):
    return row["window"],row["feed"],row["micro"]


def proof(model, html):
    history = model["history"]
    baseline = json.loads(source("ops/Ninth.json"))
    canonical = lambda x: json.dumps(x,sort_keys=True,allow_nan=False)
    require(canonical(history)==canonical(baseline["stats"]), "History differs from reviewed nine-rule totals")
    require(set(history)==set(RULES)|{"0"}, "Missing or additional rule")
    require("We subtract only positive contributions." in source("ops/Ninth.md"),"Unknown removal convention")
    require("UTC month of the recorded exit" in source("robustness/round43/Review.md"),"Wrong month basis")
    require("The four restarts lost money even before costs." in source("evidence/round41/Review.md"),"Daily restart warning")
    require("gross results fell" in source("ideas/round43/Review.md"), "Repeat signal cost claim unsupported")
    alt = {rule:{key(r):r for r in rows("ideas/round"+rule+"/Accounts.csv")} for rule in ("41","43")}
    accounts = {}
    for batch in ("43","44"):
        for r in rows("robustness/round"+batch+"/Accounts.csv"):
            rule = r["rule"].removeprefix("r") if batch=="43" else "43"
            window, feed, fee = key(r)
            k = (rule,window,feed,fee)
            require(k not in accounts, "Duplicate account")
            cash = D(r["cash"])
            month = r["best_month"]
            deduction = D(r["best_net"] if batch=="43" else r["removed"])
            after = D(r["left_cash"] if batch=="43" else r["cash_without_month"])
            positive = int(r["profitable"] if batch=="43" else r["positive"])
            require(cash-deduction==after and deduction>=0,"Month subtraction")
            require((positive>0)==bool(month)==(deduction>0), "Nonpositive month was subtracted")
            require(int(r["months"])==(16 if window=="full" else 4),"Monthly coverage")
            require(int(r["survives"])==int(after>8) and int(r["above_cash"])==int(cash>8),"Strict threshold")
            if batch=="43":
                require(r["partial"]==r["missing"]=="0","Incomplete month")
                minus_zec = D(r["net_without_zec"])+8
                sale = D(r["cash_without_best_sale"])
            else:
                minus_zec = D(r["cash_without_zec"])
                sale = D(alt[rule][key(r)]["no_best"])
                require(after==D(baseline["repeat_month"]["|".join(key(r))]),"Ninth month detail")
            if rule in alt:
                record = alt[rule][key(r)]
                require(cash==D(record["cash"]) and minus_zec==D(record["no_zec"]),"Cross-study account mismatch")
            if window=="full" and cash>8:
                require(minus_zec<8 and r.get("month_leader",r.get("month_top"))=="ZEC","ZEC attribution")
            accounts[k] = (cash,after,sale,month)
    expected = {(r,w,f,m) for r in RULES for w in ("full","restart") for f in ("kucoin","binance") for m in ("0","200")}
    require(set(accounts)==expected,"Coverage of 72 accounts")
    projection = {}
    for w in ("full","restart"):
        for rule in ("0",)+RULES:
            group = [v for (r,s,_,_),v in accounts.items() if s==w and rule in ("0",r)]
            block = history[rule][w]
            for name, idx in (("cash",0),("no_month",1),("no_best",2)):
                require(sum(v[idx]>8 for v in group)==block["counts"][name],"Incorrect count: "+name)
                values = [v[idx] for v in group]
                for exact, shown in zip((min(values),max(values)),block["ranges"][name],strict=True):
                    require(exact.quantize(D(shown))==D(shown),"Incorrect displayed range: "+name)
            if rule=="0":
                projection[w] = dict(cases=len(group),profitable=sum(v[0]>8 for v in group),
                    after_month=sum(v[1]>8 for v in group),after_sale=sum(v[2]>8 for v in group),
                    no_profitable_month=sum(not v[3] for v in group),
                    both=sum(v[1]>8 and v[2]>8 for v in group),
                    different_verdict=sum((v[1]>8)!=(v[2]>8) for v in group))
        comparisons = [(v[0],accounts["daily",s,f,m][0]) for (r,s,f,m),v in accounts.items() if s==w and r!="daily"]
        require(len(comparisons)==32 and all(a!=b for a,b in comparisons),"Daily comparison coverage")
        projection[w]["daily_led"] = sum(d>a for a,d in comparisons)
        require(sum(a>d for a,d in comparisons)==history["0"][w]["counts"]["control"], "Control ranking")
    require(all(int(r["sales"]) in (73,74) and D(r["gross"])>0 and D(r["cash"])<8
                for (w,_,_),r in alt["41"].items() if w=="full"),"Low-volatility claim")
    require(all(D(r["control"])<D(r["cash"])<8 for (w,_,_),r in alt["43"].items() if w=="restart"),
            "Repeat restart claim")
    require(all(v[0]<8 for (rule,w,_,_),v in accounts.items()
                if (w=="restart" and rule!="41") or (w=="full" and rule=="37")), "Losing-case verdict")
    winner = accounts["41","restart","binance","0"][0]
    extra = accounts["41","restart","binance","200"][0]
    require(winner.quantize(D(".0001"))==D("8.0040") and extra.quantize(D(".0001"))==D("7.9964"), "Restart precision")
    require("The short period repeats dates from the long one." in html and "cannot predict profits" in html
            and "Historical order minimums are unverified." in html and "leave other sales unchanged" in html,
            "Historical limitations missing")
    require("23 of 36" in model["steps"][4]["observation"] and "Removing the best month also left 23" in
            model["steps"][4]["observation"], "Removal warning changed")
    require("Twenty-six beat cash. Only one restart finished above $8" in model["steps"][1]["observation"],
            "Overall history warning changed")
    require("Removing the strongest coin left zero." in model["steps"][4]["observation"],
            "Asset concentration warning changed")
    for text in (
        "No long run stayed above $8 without its strongest coin.",
        "Only one restart finished above $8. Its 0.40¢ gain disappeared with higher costs.",
        "26 of 36 grew after costs. All 26 fell below $8 without ZEC. No rule passed the whole test.",
        "all four cases fell below $8 without ZEC.",
        "All four daily restarts lost money before costs.",
        "Smaller price swings left 73 or 74 sales. Each case gained before costs and lost after them.",
        "One restart reached $8.0040. The same prices with extra costs left $7.9964.",
        "Holding on a repeat signal reduced costs but gave up more in gains. Every case fell below $8 without ZEC.",
        "Every restart beat the daily rule and still lost money.",
        "All four restarts lost money. Beating another losing strategy can still leave less than $8.",
        "No long case finished above cash, even with its best sale.",
    ):
        require(text in html,"Recheck a changed or omitted strategy warning: " + text)
    issues = []
    if "The daily rule led every comparison" in html:
        issues.append("Narrow the ranking to ending cash. Daily led all 32 matched full histories, but only 7 of 32 restarts.")
    if "Above $8 without best month" in html and "profitable month" not in html:
        issues.append("Specify the best profitable UTC sale month. For 22 of 36 restarts there was no positive month to subtract.")
    if "biggest sale" in model["steps"][4]["observation"]:
        issues.append("Use largest net gain on one sale. The two 23/36 tests agree on 21 passes and differ on four cases.")
    return {"result": projection, "issues": issues}
