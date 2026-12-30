"""PIP-242. Render verified retained account values without loading price files or study code."""
import csv
from decimal import Decimal as D, localcontext
import gzip
from hashlib import sha256
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
PIN = "0d658410e3b0563d76993787cbb62ba41d93bf3847189d8ae49ca39c95234c8d"
START = 40000
MONEY = D("1e-6")
RISK = D("1e-12")
SOURCES = {
    254: "teams/adaptive_cross", 256: "adaptive_panel", 241: "multi_asset/results",
    257: "teams/company_universe/results", 266: "teams/global_rotation",
    251: "teams/growth_reserve", 240: "teams/one_portfolio",
}
REVIEWS = {n: base + "/independent" for n, base in SOURCES.items()}
REVIEWS.update({256: "teams/adaptive_panel_review", 241: "teams/allocation_verifier/scored",
                257: "teams/company_universe/independent"})
MIXED = {254, 251, 240}
CATALOG = {
    254: ("Stocks and crypto", "The adaptive rule led the equal split by 44 cents and fell behind at higher charges.",
          "Adaptive Equal Matched SPY QQQ AI Mix Trend Relative Cash"),
    256: ("Switching stock strategies", "One technology strategy ranked first in 86 of 114 months.",
          "leader blend two exclude spy qqq fixed_ai ai_growth cash"),
    241: ("Six stock and fund strategies", "The two named technology stocks were chosen after their success was known.",
          "blend spy qqq fixed_ai core_growth index_trend ai_growth sectors_us world_rotation multi_stability defensive_companies spy_year half_spy cash"),
    257: ("Annual stock selection", "The archive favors survivors, and nearly all the wider search advantage came in 2026.",
          "wide eight wide_no_nvda named first_pair spy qqq cash"),
    266: ("Global funds", "Cutting exposure reduced the worst decline but missed part of the recovery.",
          "adaptive fixed hold half stocks bonds balanced spy qqq cash"),
    251: ("Growth and reserve", "The largest decline came before the first transfer into the reserve.",
          "Split Keep Protect Hold"),
    240: ("A fixed mix or timed crypto", "The mix assumes cash can move between markets after a delay.",
          "Mix Gate Index Cash"),
}
LABELS = {
    "spy": "SPY alone", "qqq": "QQQ alone", "cash": "Idle cash",
    "mix": "SPY, bitcoin and ether", "timed": "Timed crypto allocation",
    "fixed_ai": "SPY, NVIDIA and Alphabet", "ai": "SPY, NVIDIA and Alphabet",
    "equal": "Equal split across six", "matched": "Equal split with matched funding",
    "trend": "Rising assets only", "relative": "Strength against SPY",
    "leader": "Trailing 12-month leader", "blend": "Equal split across six",
    "two": "Top two strategies", "exclude": "Leader excluding tech strategy",
    "ai_growth": "NVIDIA and Alphabet on signal", "core_growth": "80% stability, 20% growth",
    "index_trend": "SPY trend", "sectors_us": "US sector leaders",
    "world_rotation": "Regional rotation", "multi_stability": "Lower volatility mix",
    "defensive_companies": "Defensive companies", "spy_year": "SPY annual direction",
    "half_spy": "50% SPY target", "wide": "Two from up to 128 stocks",
    "eight": "Two from eight stocks", "wide_no_nvda": "Wider list without direct NVIDIA",
    "named": "Keep NVIDIA and Alphabet", "first_pair": "Keep Netflix and Amazon",
    "fixed": "Reset eight funds monthly", "half": "Keep 32.5% in cash",
    "stocks": "Stock and real estate funds", "bonds": "Two Treasury funds",
    "balanced": "60% stocks and property, 40% bonds", "split": "Split the reserve",
    "keep": "Reinvest each quarter", "protect": "Keep transfers in cash",
}
SPECIAL = {
    (254, "adaptive"): "Top two across markets", (266, "adaptive"): "Adjust eight funds",
    (266, "hold"): "Hold eight funds unchanged", (251, "hold"): "Hold original three assets",
}
NOTES = {
    "spy": "SPY tracks the S&P 500.", "qqq": "QQQ tracks the Nasdaq-100.",
    "cash": "Cash earns no interest in this comparison.",
    "mix": "Monthly targets were 80% SPY, 10% bitcoin and 10% ether.",
    "timed": "Bitcoin and ether were added only when all three assets rose in the prior month.",
    "equal": "The six approaches shared one budget equally, even if some held cash.",
    "matched": "The six approaches share the same funded fraction as the adaptive rule.",
    "trend": "Only SPY, QQQ, bitcoin and ether positions with a positive previous month were eligible.",
    "relative": "Each stock or coin had to beat SPY and gain in the prior month. QQQ needed only a gain.",
    "blend": "Six strategies shared one budget with overlapping holdings.",
    "two": "Each qualifying leader got half the budget. Unfilled halves stayed in cash.",
    "ai_growth": "Each named stock qualified for 10% only when its prior year beat cash and SPY.",
    "exclude": "The remaining strategies can still own technology shares indirectly.",
    "core_growth": "The blend of stability and growth rules has no guaranteed minimum.",
    "index_trend": "SPY qualified only when its previous monthly close exceeded its ten-month average.",
    "sectors_us": "Up to four of nine US sector funds qualified for one quarter of the account each.",
    "world_rotation": "The model compared US and overseas stock funds and could also hold gold, Treasuries and cash.",
    "multi_stability": "The model favored smaller price moves across SPY, gold and Treasury funds.",
    "defensive_companies": "Up to three companies qualified based on prior declines and performance in weak months.",
    "spy_year": "SPY qualified only after a positive twelve-month return.",
    "half_spy": "The model reset a half-SPY, half-cash target monthly.",
    "wide_no_nvda": "Two companies received 10% targets each alongside 80% SPY, which can still hold NVIDIA.",
    "first_pair": "Targets were 80% SPY and 10% each in Netflix and Amazon, the first January picks.",
    "fixed": "The model reset stock, property, gold and bond fund weights each month.",
    "half": "The model kept half the original stock and real estate allocation in idle cash.",
    "balanced": "Listed real estate counted within the 60% stock and property allocation.",
    "split": "Half of each transfer stayed in cash and half could buy SPY. Both portions count in the balance.",
    "keep": "Every quarter Growth sells all positions before reinvesting.",
    "protect": "All transfers stay in idle cash within the account.",
    "stocks": "The property fund holds listed real estate.",
    "bonds": "Treasury funds change in value and carry price risk.",
}
for k in ("ai", "named", "fixed_ai"):
    NOTES[k] = "Targets were 80% SPY, 10% NVIDIA and 10% Alphabet A, chosen with hindsight."
EXTRA = {
    (254, "adaptive"): "After six months of equal weights, each of the top two positive strategies could receive half the budget.",
    (256, "leader"): "Each month the strongest positive result over the previous twelve months set the allocation.",
    (257, "wide"): "Each January the two strongest stocks from the prior year received 10% each alongside 80% SPY.",
    (257, "eight"): "The model picked two of eight surviving companies each year, targeting 10% each alongside 80% SPY.",
    (266, "adaptive"): "After a joint fall the model shifted some stock and property exposure to Treasuries or cash.",
    (266, "hold"): "The original units were held through the last month.",
    (251, "hold"): "The combined weight of bitcoin and ether could rise far beyond the starting 20%.",
}


def need(ok, problem):
    if not ok:
        raise ValueError(problem)


def digest(blob):
    return sha256(blob).hexdigest()


def load_inputs():
    manifest = (HERE / "Inputs.json").read_bytes()
    need(digest(manifest) == PIN, "Input list changed")
    files = {}
    for name, entry in json.loads(manifest)["files"].items():
        p = LAB / name
        need(p.resolve() == p and p.is_relative_to(LAB) and p.is_file(), "Unexpected path " + name)
        raw = p.read_bytes()
        need(len(raw) == entry["bytes"] and digest(raw) == entry["sha256"], "Input changed " + name)
        files[name] = raw
    return files


def records(raw):
    with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f, strict=True)
        need(reader.fieldnames and len(reader.fieldnames) == len(set(reader.fieldnames)), "Duplicate columns")
        for row in reader:
            need(None not in row and None not in row.values(), "Malformed row")
            yield row


def calendar(n):
    first = 2020 if n in MIXED else (2017 if n == 256 else 2016)
    return [f"{m // 12:04d}-{m % 12 + 1:02d}" for m in range(first * 12, 2026 * 12 + 6)]


def select(n, rows, dates, *, months=False):
    grouped = {k: [] for k in CATALOG[n][2].split()}
    for r in rows:
        if n in MIXED:
            if r["span"] != "Long" or r["cost"] != "Base" or (n != 251 and r["mode"] != "Keep"):
                continue
            name = r["policy"]
        else:
            if r["cost"] != "standard" or r["mode"] != "retain":
                continue
            if not months and (r["start"], r["end"]) != (dates[0], dates[-1]):
                continue
            name = r["strategy"]
        if name in grouped:
            grouped[name].append(r)
    for k, group in grouped.items():
        if months:
            need([r["month"] for r in group] == dates, f"{n} {k} missing, repeated or out-of-order month")
        else:
            need(len(group) == 1, f"{n} {k} expected exactly one account")
            grouped[k] = group[0]
    return grouped


def read_set(files, n, independent, dates):
    parent = (REVIEWS if independent else SOURCES)[n] + "/"
    if independent and n == 251:
        # The published independent audit commits to every field of both lead files.
        report = json.loads(files[parent + "Reconciled.json"])
        ref = files[parent + "Independent.json"]
        need(report["independent"] == digest(ref), "Reserve snapshot mismatch")
        for kind, path, size in (("monthly", "Monthly.csv", 13440), ("runs", "Runs.csv", 980)):
            check = report[kind]
            need(check["seen"] == size and check["differences"] == 0 and
                 check["lead_hash"] == digest(files[SOURCES[n] + "/" + path]), "Reserve comparison mismatch")
            need(all(D(check["maxima"][k]) == 0 for k in ("economic", "paid", "fees", "sales")), "Reserve field mismatch")
        ref = json.loads(ref)["studies"]
        return {k: ref[f"Long/{k}/Base"] for k in CATALOG[n][2].split()}, None, None
    if independent and n == 266:
        ref = json.loads(gzip.decompress(files[parent + "Model.json.gz"]), parse_float=D)
        accounts, monthly = ref["Accounts"], ref["Months"]
    else:
        account = {240: "Checks" if independent else "Summary", 251: "Runs"}.get(n, "Accounts")
        accounts = records(files[parent + account + ".csv"])
        monthly = records(files[parent + ("Monthly.csv" if n == 251 else "Months.csv")])
    daily = select(n, records(files[parent + "Daily.csv"]), dates) if n == 240 else None
    return select(n, accounts, dates), select(n, monthly, dates, months=True), daily


def close(a, b, context, tol=MONEY):
    a, b = D(a), D(b)
    need(a.is_finite() and b.is_finite() and abs(a-b) <= tol, context)


def count(x):
    v = D(x)
    need(v.is_finite() and v >= 0 and v == int(v), "Invalid count")
    return int(v)


def verify(n, name, row, months, daily, ref, other, ref_daily):
    where = f"{n} {name}"
    mixed = n in MIXED
    field = "economic" if mixed else "closing"
    gain = "change" if mixed else "net"
    risk = "max_drawdown" if n == 254 else "drawdown"
    closure = "sales" if n == 251 else "closures"
    fees, total = D(0), D(START)
    values, gains = [], []
    counters = dict.fromkeys(("buys", "sales", closure), 0)
    max_drop = D(0)
    for j, m in enumerate(months):
        stamp = where + " " + m["month"]
        value, change = D(m[field]), D(m[gain])
        need(value.is_finite() and value > 0 and D(m["paid"]) == 0, stamp + " unavailable balance or payout")
        close(value - total, change, stamp + " gain")
        if mixed:
            need(value == D(m["liquid"]), stamp + " distributed balance")
            need(count(m["blocked" if n == 251 else "refused"]) == 0, stamp + " refusal")
            if n == 251:
                close(sum(D(m[k]) for k in ("growth", "invested", "locked", "unlocked")), value, stamp + " Core")
            else:
                basis = D(m["basis" if n == 254 else "open_cost"])
                close(D(m["cash"]) + basis, START + D(m["realized"]), stamp + " cost basis")
                need(D(m["due"]) == 0, stamp + " pending withdrawal")
                if n == 254:
                    close(value - START - D(m["realized"]), m["open_pnl"], stamp + " open gain")
            need(D(m["fees"]) >= fees, stamp + " cumulative charges decreased")
            fees = D(m["fees"])
        else:
            need(D(m["opening"]) == total, stamp + " opening")
            need(D(m["fees"]) >= 0, stamp + " invalid fees")
            fees += D(m["fees"])
            need(D(m["daily_min"]) <= value <= D(m["daily_max"]), stamp + " daily range")
            need(D(m["drawdown"]) >= max_drop, stamp + " daily drawdown decreased")
            max_drop = D(m["drawdown"])
        for k in counters:
            v = count(m[k])
            if n == 251:
                need(v >= counters[k], stamp + " cumulative orders decreased")
                counters[k] = v
            else:
                counters[k] += v
        if other is not None:
            audit = other[j]
            need(m["month"] == audit["month"] and D(audit["paid"]) == 0, stamp + " independent calendar or payment")
            for k in (field, gain, "fees"):
                close(m[k], audit[k], stamp + " independent " + k)
            for k in counters:
                need(count(m[k]) == count(audit[k]), stamp + " independent " + k)
            if not mixed:
                close(m["drawdown"], audit["drawdown"], stamp + " independent risk", RISK)
        values.append(value)
        gains.append(change)
        total = value
    end = "final" if n == 251 else "cash"
    for record in (row, ref):
        need(D(record["paid"]) == 0, where + " paid account")
        close(total, record[end], where + " final")
        close(fees, record["fees"], where + " total fees")
        if "net" in record:
            close(total - START, record["net"], where + " total gain")
        if "months" in record or "n" in record:
            need(count(record.get("months", record.get("n"))) == len(values), where + " length")
        for k,v in counters.items():
            if k in record:
                need(count(record[k]) == v, where + " total " + k)
        for key in ("loss_months", "negative", "losses"):
            if key in record:
                need(count(record[key]) == sum(x < 0 for x in gains), where + " losses")
        for key in ("goal_months", "gain_months", "winners4000", "q4net"):
            if key in record:
                need(count(record[key]) == sum(x >= 4000 for x in gains), where + " target months")
    if mixed:
        close(total - START, months[-1]["realized"], where + " terminal realization")
        if n != 251:
            close(months[-1]["cash"], total, where + " terminal cash")
        else:
            # The reserve rule sells entire positions. Its independent journal confirms this.
            expected = 3 if name == "Hold" else 3 * (len(values) // 3) + int(name == "Split")
            need(counters["sales"] == expected, where + " full liquidation count")
            close(values[11], ref["months_12"], where + " year one")
            close(values[15], ref["months_16"], where + " month sixteen")
    if n == 240:
        for record in (daily, ref_daily):
            need(count(record["days"]) == 2373, where + " daily coverage")
            close(record["economic"], total, where + " daily terminal")
        close(row["drawdown"], daily["monthly_drawdown"], where + " monthly risk", RISK)
    risk_record, risk_check = (daily, ref_daily) if n == 240 else (row, ref)
    drop = D(risk_record[risk])
    close(drop, risk_check[risk], where + " independent daily risk", RISK)
    if not mixed:
        close(drop, max_drop, where + " peak daily risk", RISK)
    need(0 <= drop <= 1 and counters[closure] <= counters["sales"], where + " risk or closures")
    peak = D(START)
    for v in values:
        peak = max(peak, v)
        need(1-v/peak <= drop+RISK, where + " daily risk below observed monthly risk")
    key = {"Gate": "timed", "Index": "spy"}.get(name, name.lower())
    if key == "cash":
        need(all(v == START for v in values) and fees == drop == counters[closure] == 0, where + " idle cash")
    result = dict(key=key, label=SPECIAL.get((n, key)) or LABELS[key], values=values,
                  drop=drop, closures=counters[closure], fees=D(row["fees"]))
    note = EXTRA.get((n, key)) or NOTES.get(key)
    if note:
        result["asset_note"] = note
    return result


def build(files):
    studies, index = [], {}
    with localcontext() as ctx:
        ctx.prec = 80
        for n, (label, note, policies) in CATALOG.items():
            dates = calendar(n)
            rows, months, daily = read_set(files, n, False, dates)
            checks, independently, risk = read_set(files, n, True, dates)
            series = []
            for k in policies.split():
                item = verify(n, k, rows[k], months[k], daily[k] if daily else None, checks[k],
                              independently[k] if independently else None, risk[k] if risk else None)
                series.append(item)
                index[n, item["key"]] = item
            studies.append(dict(id=n, label=label, note=note, initial=START, dates=dates, series=series))
        for n, m, key, other in ((254,240,"mix","mix"), (254,240,"spy","spy"),
                                  (241,257,"fixed_ai","named"), (241,257,"spy","spy"),
                                  (241,257,"qqq","qqq"), (241,266,"spy","spy"), (241,266,"qqq","qqq")):
            left, right = index[n,key], index[m,other]
            for a,b in zip(left["values"], right["values"], strict=True):
                close(a, b, f"Shared {key} differs in {n} and {m}")
            for field,tol in (("fees",MONEY),("drop",RISK),("closures",0)):
                close(left[field], right[field], f"{key} {field} differs in {n} and {m}", tol)
        reserve, original = studies[-2:]
        need(reserve["id"] == 251 and original["id"] == 240 and reserve["dates"] == original["dates"], "Control calendar")
        for key in ("mix","spy","cash"):
            reserve["series"].append(dict(index[240,key], source_id=240))
    return {"studies": studies}


def encode(obj):
    """Write exact numeric literals, without any conversion to binary floats or rounding to cents."""
    if isinstance(obj, D):
        need(obj.is_finite(), "Non-finite decimal")
        return str(obj)
    if isinstance(obj, dict):
        return "{" + ",\n".join(json.dumps(k) + ":" + encode(v) for k,v in obj.items()) + "}"
    if isinstance(obj, list):
        return "[" + ",".join(encode(v) for v in obj) + "]"
    return json.dumps(obj, ensure_ascii=True, allow_nan=False)


def runtime():
    need(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site and
         sys.flags.dont_write_bytecode and __debug__, "Use Python 3.12 -B -I -S")


def main():
    runtime()
    need(sys.argv[1:] in ([], ["--write"]), "Expected no arguments or --write")
    data = build(load_inputs())
    blob = (encode(data) + "\n").encode("ascii")
    need(json.loads(blob, parse_float=D) == data, "Serialization changed a value")
    path = HERE / "Panel.json"
    if sys.argv[1:] and not path.exists():
        with path.open("xb") as f:
            f.write(blob)
    need(path.resolve() == path and path.read_bytes() == blob, "Panel differs. Preserve the original and investigate.")
    series = [s for g in data["studies"] for s in g["series"]]
    print(len(data["studies"]), "studies,", len(series), "series,", sum(len(s["values"]) for s in series), "month ends,", digest(blob))


if __name__ == "__main__":
    main()
