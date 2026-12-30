"""Read-only three-way crosswalk for PIP-191. No outside code execution."""
import csv
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sys

HOME = Path(__file__).resolve().parent
PINS = {
    "Frozen.sha256": "0899fa1aa1a3f1a31af4ec2555e8044f924e1a06a5ce6935c74840e4771bca7d",
    "Monthly.csv": "28b89addcb607cfb44732d446faeb98bd03b8678354a13aa12b759fbcd6756a5",
    "Matched.csv": "43916455e12cba74944136c178960e5056524227aa335ab87e1e97189c529385",
    "Results.json": "09844c1913529da80d36a7b5a624a32ff86ffaccaac329bf7eb6a8f47bf1897f",
    "reviewer/Audit.json": "9f40b670c28d3535d62a3c6686b05e2cad94c6a8f9373795de35063643206222",
    "critic/Audit.json": "1e5b15b2b415f9ace78a13fa83f20ecef1f5c3ea2e3afdc834a84b401d9531ab",
}


def equal(x, y, name):
    if x != y:
        raise ValueError((name, x, y))


def sha(s):
    return sha256(s).hexdigest()


def read():
    files = {s: (HOME / s).read_bytes() for s in PINS}
    for k, v in files.items():
        equal(sha(v), PINS[k], k)
    lead, peer, skeptic = (json.loads(files[name]) for name in ("Results.json", "reviewer/Audit.json",
                                                              "critic/Audit.json"))
    equal(lead["plan"], skeptic["lead_plan_sha256"], "critic protocol")
    equal(lead["plan"], peer["seal"]["plan"], "reviewer protocol")
    equal(peer["seal"]["sha256"], sha((HOME / "reviewer/audit.py").read_bytes()), "reviewer code")
    equal(skeptic["checker_sha256"], sha((HOME / "critic/check.py").read_bytes()), "critic code")
    monthly = list(csv.DictReader(StringIO(files["Monthly.csv"].decode("ascii"))))
    rows = list(csv.DictReader(StringIO(files["Matched.csv"].decode("ascii"))))
    total = 0
    summaries = {}
    for phase in ("validation", "later"):
        a = lead[phase]
        b = peer["windows"][phase]
        c = skeptic["periods"][a["interval"][0][:7]]
        n = a["matched_sales"]
        equal(n, b["coverage"]["paired"], "pair count")
        equal(n, c["matched"]["pairs"], "critic count")
        equal(sum(b["coverage"]["missing"].values()), 0, "coverage")
        equal(a["source"]["unusable"], [], "lead coverage")
        equal(a["source"]["checked_asset_hours_including_168h_warmup"], 7 * b["coverage"]["per_symbol"], "bars")
        equal(a["sol_control"]["hours_checked"], b["coverage"]["sol_bars"], "SOL hours")
        equal(b["fee_sign_reversals"], a["months_positive_only_if_cheaper"], "sign switches")
        equal(a["cheaper_difference"]["gain"], c["matched"]["net_difference"], "fee change")
        equal(a["cheaper_difference"]["fixed"], c["matched"]["fixed_fee_difference"], "fixed fees")
        equal(a["cheaper_difference"]["proportional"], c["matched"]["proportional_fee_difference"], "percentage fees")
        events = [x for x in rows if x["key"] == "majors|11|" + phase]
        equal(len(events), n, "trade rows")
        out = {}
        for case in ("lower", "standard"):
            x, y, z = a[case], b["cases"][case], c[case]
            equal(a["audit"], z["audit"], "source audit")
            equal(z["unresolved"], None, "complete")
            equal(z["ticket_sizes"], [620000], "fixed")
            equal(x["net_per_month"], y["vector"], "peer net")
            equal(x["net_per_month"], list(z["sales_by_month"].values()), "critic net")
            equal(x["net"], y["net"], "total")
            equal(x["net"], z["net"], "total")
            equal(x["sol"], y["hold"], "hold")
            equal(x["sol"], z["hold_sol"], "hold")
            equal(x["by_asset"], y["asset"], "asset")
            equal(x["by_asset"], z["by_asset"], "asset")
            equal(x["wins"], y["wins"], "wins")
            equal(a["cross_month"], z["crossing_months"], "carried")
            d = x["drawdown"]["largest_amount"]
            equal([d["fall"], d["peak_utc"], d["trough_utc"]], z["settled_draw"], "drawdown")
            for role in ("peak", "trough"):
                equal([d[role + "_utc"], d[role]], y["dd"][role], role)
            equal(d["recovered_utc"], y["dd"]["recovery"], "recovery")
            sw = x["swings"]["largest_downward"]
            equal([sw["before"], sw["after"], sw["difference"]], y["drop"], "monthly declines")
            for key, summary in x["omissions"].items():
                peer_drop = y["omit"]["union" if key == "month_or_asset" else key]
                equal([summary["sales"], summary["actual_schedule_net"], summary["minimum_sales_met"],
                       summary["survives"]], [peer_drop["n"], peer_drop["net"], peer_drop["enough"],
                                               peer_drop["above_controls"]], key)
                if key != "month_or_asset":
                    sanity = z["omission_funding"][key]
                    equal([summary["sales"], summary["actual_schedule_net"], summary["first_block"] is None],
                          [sanity["retained"], sanity["net"], sanity["funded"]], "critic removal")
            for line, reference in zip([m for m in monthly if m["window"] == phase and m["scenario"] == case],
                                       y["months"], strict=True):
                equal(line["sale_month"], reference["month"], "month")
                for left, right in (("sales", "n"), ("net", "net"), ("winners", "wins"), ("losers", "losses"),
                                    ("flat", "flat"), ("stops", "stops"), ("entry_debits", "debits"),
                                    ("sale_credits", "credits"), ("free_cash_end", "free"),
                                    ("cost_still_open", "committed"), ("entries_last_month", "crossover"),
                                    ("settled_at_start", "opening")):
                    equal(int(line[left]), reference[right], left)
                equal(int(line["net"]), sum(int(e[case]) for e in events if e["sale_month"] == line["sale_month"]),
                      "row aggregation")
            out[case] = {"three_way_net": x["net"], "three_way_sale_months": x["net_per_month"],
                         "three_way_draw": z["settled_draw"], "reviewed_months": len(y["months"]),
                         "omission_replays": len(x["omissions"])}
            total += n
        summaries[phase] = out
    equal(total, len(rows) * 2, "distinct scenarios")
    equal(len(monthly), 24, "calendar cells")
    return {"pins": PINS, "checker": sha(Path(__file__).read_bytes()), "windows": summaries,
            "matched_unique_sales": len(rows), "sales_at_both_costs": total,
            "scope": "The two independent R1 six-month intervals only. Critic auxiliary exploration figures excluded."}


if __name__ == "__main__":
    equal(sys.argv[1:] in ([], ["--record"]), True, "mode")
    content = (json.dumps(read(), sort_keys=True, indent=2) + "\n").encode("ascii")
    path = HOME / "Agreement.json"
    if sys.argv[1:]:
        with path.open("xb") as handle:
            handle.write(content)
    equal(content, path.read_bytes(), "agreement receipt")
    print("PASS", sha(content))
