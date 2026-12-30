"""Audit existing monthly ledgers. No market reads, position changes or rescaling."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import csv
import io
import json
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
START = D(40000)
PACE = D(4000)
PINS = {
    "sprint50/robust/Plan.md": "6bfe94cdfe321a5a242c2cb1eb4de593df9b0ecf3038764555810e1856a95e2f",
    "pulse33/ideas/critic/Check.json": "b205cfd98b6709edf50c44d517828c8541013b929464d47eff94010415a0e403",
    "pulse33/ideas/Result.json": "a4b2cfc48ad924207c478e8a4d752f185b3ee3d5d8164fa794457ae119f9c5c1",
    "pulse33/robustness/Months.csv": "6a2fe5361a1a1ef39f95a0e78471e09fe68c2f4ff43ad5a6295eaef556624d71",
    "pulse33/robustness/Result.json": "db370e3aca09244930ee95b479200c672df440eedc2bd28b6eefbe80e0a180af",
    "pulse33/robustness/Plan.md": "4a6f61d102aadf41a496a45a424dc8f977f34a6e3bb7457553e19bc7d3996023",
    "pulse33/robustness/replay.py": "b3f8820b65d8d40ee937a7144bd01d99a7b606fea1d9efc07548aa2130d40541",
}


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def dollars(value):
    return format(value, ".2f")


def drawdown(values):
    peak = values[0]
    worst = D(0)
    for v in values:
        peak = max(v, peak)
        worst = max(worst, 1 - v/peak)
    return dollars(100 * worst)


def audit():
    files = {}
    for name, pin in PINS.items():
        raw = (LAB / name).read_bytes()
        require(sha256(raw).hexdigest() == pin, "Changed input " + name)
        files[name] = raw
    stock = json.loads(files["pulse33/ideas/Result.json"], parse_float=D)
    coin = json.loads(files["pulse33/robustness/Result.json"])
    for src in (stock, coin):
        require(src["orders"] == 0 and src["research_only"] is True, "Research boundaries")
    paths = {}
    missing = {}
    for row in json.loads(files["pulse33/ideas/critic/Check.json"])["cases"]:
        if row["capital"] != START:
            continue
        period, name, fee = row["period"], row["rule"], row["cost"]
        key = "/".join(("stock", period, name, fee))
        src = stock["accounts"]["40000"][fee if period == "full" else fee + "_" + period][name]
        points = [(m["month"], D(m["closing"]), None, None) for m in row["monthly"]]
        require(key not in paths, "Duplicate " + key)
        paths[key] = (points, src["first_12_net"], src["cash"], src["months"],
                      src["drawdown_pct"], src["losing_months"])
    groups = {}
    reader = csv.DictReader(io.StringIO(files["pulse33/robustness/Months.csv"].decode("ascii")))
    for row in reader:
        if D(row["budget_usd"]) != START:
            continue
        key = "/".join(("coin", row["span"], row["strategy"], row["cost"]))
        seq = groups.setdefault(key, [])
        mark, cash, n = D(row["liquidation_usd"]), D(row["cash_usd"]), int(row["open_positions"])
        prev = seq[-1][1] if seq else START
        require(abs(mark-prev-D(row["change_usd"])) < D("0.000000001"), "Change " + key)
        require(0 <= cash <= mark and (mark == cash) == (n == 0), "Cash mismatch " + key)
        seq.append((row["month"], mark, cash, n))
    for row in coin["cases"]:
        if D(row["budget_usd"]) != START:
            continue
        key = "/".join(("coin", row["span"], row["strategy"], row["cost"]))
        require(key not in paths and key not in missing, "Duplicate " + key)
        if row["status"] == "withheld":
            require(key not in groups and row["end_usd"] is None, "Filled incomplete " + key)
            missing[key] = {k:row[k] for k in ("completed_months", "open_positions", "blocked_exit",
                                             "blocked_asset", "blocked_reason", "end_usd")}
            continue
        points = groups.pop(key)
        require(points[-1][3] == 0, "Unclosed endpoint " + key)
        paths[key] = (points, D(row["first12_net_usd"]), D(row["end_usd"]),
                      row["months"], D(row["drawdown_pct"]), row["loss_months"])
    require(not groups and len(paths) == 34 and len(missing) == 2, "Case inventory")
    rows = {}
    passes = {}
    for key, (points, year1, final, count, daily, losses) in sorted(paths.items()):
        market, period, name, fee = key.split("/")
        first_y = {"early":2016, "full":2016, "late":2021, "Long":2020, "Late":2024}[period]
        dates = [m[0] for m in points]
        require(count == len(points) >= 28, "Insufficient history " + key)
        require(dates == [f"{first_y+i//12}-{i%12+1:02}" for i in range(count)], "Calendar " + key)
        values = [START] + [m[1] for m in points]
        changes = [b-a for a,b in zip(values, values[1:])]
        require(dollars(values[12]-START) == dollars(year1) and dollars(values[-1]) == dollars(final),
                "Published values " + key)
        require(sum(c < 0 for c in changes) == losses, "Loss months " + key)
        at12, at16, at_end = (values[t] >= START + PACE*t for t in (12,16,count))
        rows[key] = dict(first=dates[0], last=dates[-1], months=count, invested=name.lower()!="cash",
                         m12=dollars(values[12]), m16=dollars(values[16]), final=dollars(values[-1]),
                         pass12=at12, pass16=at16, pass_final=at_end,
                         pass_after12=values[-1]-values[12]>=PACE*(count-12),
                         all_three=at12 and at16 and at_end)
        if not at16:
            continue
        date16, amount16, cash16, open16 = points[15]
        require(market == "coin" and period == "Long" and name in ("Fixed","Hold"), "Unexpected pass")
        later = paths["coin/Late/" + name + "/" + fee][0]
        rate = D(coin["cost_bps_per_side"][fee])/10000
        strongest = max(range(16), key=changes.__getitem__)
        weakest = min(range(16,28), key=changes.__getitem__)
        gap = next((dates[t-1] for t in range(17,count+1) if values[t] < START + PACE*t), None)
        passes[key] = dict(
            m16_date=date16, m16_value=dollars(amount16), m16_cash=dollars(cash16),
            m16_open_positions=open16, m16_net_open_value=dollars(amount16-cash16),
            m16_implied_fee_on_open_marks=dollars((amount16-cash16)*rate/(1-rate)),
            per_side_bps=int(rate*10000), m16_cushion=dollars(amount16-START-16*PACE),
            m1_16_month_end_drawdown_pct=drawdown(values[:17]),
            m1_16_losses=sum(c<0 for c in changes[:16]), m1_16_gains_at_4000=sum(c>=PACE for c in changes[:16]),
            m1_16_best_month=dates[strongest], m1_16_best_gain=dollars(changes[strongest]),
            m16_less_largest_gain=dollars(amount16-changes[strongest]),
            first_later_below_pace=gap, m17_change=dollars(changes[16]), m28=dollars(values[28]),
            m17_28_net=dollars(values[28]-amount16), m17_28_losses=sum(c<0 for c in changes[16:28]),
            m17_28_worst_month=dates[weakest], m17_28_worst_loss=dollars(changes[weakest]),
            m17_to_end_mean=dollars((values[-1]-amount16)/(count-16)),
            m17_to_end_losses=sum(c<0 for c in changes[16:]), final_gap=dollars(values[-1]-START-PACE*count),
            full_mean=dollars((values[-1]-START)/count), full_daily_drawdown_pct=dollars(daily),
            full_month_end_drawdown_pct=drawdown(values),
            jan_2024_m16=dollars(later[15][1]), jan_2024_m16_open_positions=later[15][3])
    totals = {field:sum(row[field] for row in rows.values())
              for field in ("invested", "pass12", "pass16", "pass_after12", "pass_final", "all_three")}
    totals.update(completed=len(rows), withheld=len(missing),
                  m16_settled=sum(row["m16_open_positions"] == 0 for row in passes.values()),
                  m16_unique_calendar_spans=len({(rows[k]["first"],row["m16_date"]) for k,row in passes.items()}),
                  m16_then_next_year_at_pace=sum(D(row["m17_28_net"]) >= PACE*12 for row in passes.values()))
    return dict(research_only=True, orders=0, new_observations=0, source_sha256=PINS,
                code_sha256=sha256(Path(__file__).read_bytes()).hexdigest(),
                totals=totals, month16=passes, withheld=missing, complete=rows)


if __name__ == "__main__":
    require(sys.version_info[:2] == (3,12) and sys.flags.dont_write_bytecode
            and sys.flags.isolated and sys.flags.no_site, "Use Python 3.12 -B -I -S")
    print(json.dumps(audit(), sort_keys=True, indent=2, allow_nan=False))
