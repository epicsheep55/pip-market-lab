"""Verify sealed, funded records and aggregate integer settlement gains in UTC."""
from collections import Counter
import csv
from datetime import datetime, timedelta, UTC
from decimal import Decimal
from hashlib import sha256
from itertools import product
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
AGREEMENTS = {
    "daily": "a1f2e7d20fa3356943ccc740ae271965bf89cef88d4ef2cae295a238c163bec3",
    "r25": "06ca4157ecc44a62128aa8cf62d98a08e1d184b574912ffc4508d822916261f9",
    "r27": "c8e21b3714da34eccfcc7e5788d2e81622e9d60bfa4c807c17596834bdff6dba",
    "r29": "705053a7a98842c46a4532e211da7062e65015ad9686dd2d83cb8294236ebb59",
    "r31": "e63a4682ce34b9d833bced1189816d45ab240040754350e3887d680069588a0b",
    "r35": "e5577d6b2cec657d6e68a120893e173d52da9f8692044e4a18317848bef96b4e",
    "r37": "f9728dae50503932f71c8ac3534af270e93c66e10ea161ebbbdfe207fef9543c",
    "r41": "f565d9c2234225dfd3540a27a8df23d6a22676b796b4ae880ee8342d6f70e11c",
}
H = timedelta(hours=1)
STARTS = {"full": datetime(2025,8,1,tzinfo=UTC), "restart": datetime(2026,8,1,tzinfo=UTC)}
END = datetime(2026,12,1,tzinfo=UTC)
SCALE = 10**12
KEYS = tuple(product(STARTS, ("kucoin","binance"), ("0","200")))
STATUSES = {"blank","busy","close","open","budget","late","bought"}


def require(condition, issue):
    if not condition:
        raise ValueError(issue)


def value(text):
    x = Decimal(text)
    require(x.is_finite(), "Nonfinite payment")
    a,b = x.as_integer_ratio()
    n, fraction = divmod(a*SCALE, b)
    require(fraction == 0, "Unrepresented precision")
    return n


def dollars(n):
    a,b = divmod(abs(n), SCALE)
    return ("-" if n < 0 else "") + f"{a}.{b:012d}"


def checked(path, expected):
    digest = sha256()
    with path.open("rb") as src:
        for block in iter(lambda: src.read(65536), b""):
            digest.update(block)
    require(digest.hexdigest() == expected, path.name)
    return path


def archive(rule):
    daily = rule == "daily"
    base = ROOT / ("source" if daily else "ideas/round" + rule[1:])
    manifest = json.loads(checked(base/"Agreement.json", AGREEMENTS[rule]).read_text(encoding="ascii"))
    if daily:
        manifest = json.loads(checked(base/"Receipt.json", manifest["primary"]).read_text(encoding="ascii"))
    def stream(name):
        file = checked(base/name, manifest["files"][name])
        with file.open(encoding="ascii", newline="") as src:
            for r in csv.DictReader(src,strict=True):
                if daily and (r["mode"] != "daily" or r["signal"] != r["execution"]):
                    continue
                key = r["window"], r["signal"] if daily else r["feed"], r["micro"]
                require(key in KEYS, "Unrecognized ledger")
                yield key, r
    accounts = list(stream("Accounts.csv"))
    require(len(accounts)==8 and set(dict(accounts))==set(KEYS), "Missing or duplicate account")
    sales = {key: [] for key in KEYS}
    purchases = {key: [] for key in KEYS}
    times = {k: STARTS[k[0]] for k in KEYS}
    for k, row in stream("Reviews.csv"):
        times[k] = review(times[k], row, purchases[k])
    require(all(t == END for t in times.values()), "Incomplete review calendar")
    for key, row in stream("Sales.csv"):
        sales[key].append(row)
    return {key: summarize(key, account, sales[key], purchases[key]) for key, account in accounts}


def review(expected, row, purchases):
    status = row["status"]
    require(expected < END and row["decision"] == expected.strftime("%Y-%m-%dT%H:00Z"),
            "Missing, duplicate or unordered six-hour review")
    require(status in STATUSES, "Unresolved review")
    if status == "bought":
        purchases.append((row["decision"], row["symbol"]))
    return expected + 6*H


def calendar(window):
    begin = STARTS[window]
    return [f"{year:04d}-{month:02d}" for year in range(begin.year, END.year+1)
            for month in range(1,13) if begin <= datetime(year,month,1,tzinfo=UTC) < END]


def aggregate(window, realized):
    amounts, counts = Counter(), Counter()
    expected = calendar(window)
    for month, gain in realized:
        require(month in expected, "Sale outside account calendar")
        amounts[month] += gain
        counts[month] += 1
    total = sum(amounts.values())
    best = max([0] + list(amounts.values()))
    label = next((m for m in expected if best > 0 and amounts[m] == best), "")
    return dict(n=sum(counts.values()), net=dollars(total), best_month=label, best_net=dollars(best),
                remaining=dollars(total-best),
                months={m:dict(n=counts[m], net=dollars(amounts[m])) for m in expected})


def at_hour(text):
    t = datetime.fromisoformat(text)
    require(text == t.strftime("%Y-%m-%dT%H:00Z") and t.minute==0, "Wrong UTC timestamp")
    return t


def summarize(key, account, sales, purchases):
    window, feed, micro = key
    require(account["missing"] == account["unresolved"] == "0" and not account.get("problem")
            and not value(account.get("outstanding_debit","0")), "Incomplete settlements")
    require(len(sales) == len(purchases) == int(account["sales"]), "Missing or duplicated sale")
    previous = STARTS[window] - H
    balance = 8 * SCALE
    fixed = int(micro)*10**6
    realized = []
    positives = stops = gross = 0
    for row, identity in zip(sales, purchases, strict=True):
        require(identity == (row["decision"],row["symbol"]), "Purchase mismatch")
        decision, entry, exit_at = [at_hour(row[k]) for k in ("decision","entry","exit")]
        require(previous < decision and decision.hour % 6==0 and entry==decision + H
                and entry <= exit_at < END, "Invalid chronology")
        reason = row["reason"]
        require((reason=="time" and exit_at==entry+24*H) or
                (reason=="stop" and exit_at<entry+24*H) or
                (reason=="early" and entry<exit_at<entry+24*H), "Exit inconsistent with reason")
        previous = exit_at
        q, buy, sell, debit, credit, cap = [value(row[k]) for k in
                                           ("units","buy","sell","debit","credit","cap")]
        require(min(q,buy,sell,debit,credit)>0 and debit<=cap<=62*SCALE//100 and
                10*cap<=balance and q*buy>=42*SCALE*SCALE//100, "Unpriced or unfunded lot")
        require(q*buy*1001 == (debit-fixed)*1000*SCALE and q*sell*999 == (credit+fixed)*1000*SCALE,
                "Payment arithmetic")
        gain = credit - debit
        balance += gain
        require(value(row["net"]) == gain and value(row["settled"]) == balance, "Incorrect settled cash")
        realized.append((exit_at.strftime("%Y-%m"), gain))
        positives += gain > 0
        stops += reason == "stop"
        gross += value(row["gross"])
    require(balance == value(account["cash"]) == value(account.get("remaining_cash",account["cash"])),
            "Incorrect closing balance")
    require(gross == value(account["gross"]) and gross - value(account["cost"]) == balance - 8*SCALE
            and positives == int(account["positive"]) and stops == int(account["stops"]), "Account totals")
    result = aggregate(window, realized)
    require(value(result["net"]) == balance - 8*SCALE and result["n"] == len(sales), "Monthly totals")
    return result


def analyze(cases):
    # The caller's rows are deliberately unused. Read all eight sealed ledgers.
    result = {"|".join((rule, *key)): details for rule in AGREEMENTS
              for key,details in archive(rule).items()}
    require(len(result)==64, "Incomplete case coverage")
    return result
