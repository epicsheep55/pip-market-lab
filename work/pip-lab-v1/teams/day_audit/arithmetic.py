"""PIP-60 independent arithmetic on period-level summaries. No operational data or app imports."""
from collections import Counter
from datetime import datetime
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace
import math

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "visit_audit/windows.py"
if PRIOR != PRIOR.resolve() or sha256(PRIOR.read_bytes()).hexdigest() != "c32ba946d95ac500f22177762c23d244f53ac3889144b8d0963f75c006902239":
    raise ValueError("prior aggregate validator changed")
W = SimpleNamespace(**run_path(str(PRIOR)))
TIMES = ["2026-12-27T23:10Z", "2026-12-27T23:30Z"] + ["2026-12-28T" + s + "Z" for s in
         "01:00 02:30 04:00 05:30 07:30 09:30 11:30 13:30 15:30 17:30 19:30 21:30 23:00".split()]
EDGES = tuple(int(datetime.fromisoformat(s).timestamp()) for s in TIMES)
WINDOWS = tuple(zip(EDGES, EDGES[1:]))
STRATA = {"exploratory": (0,), "underway": (1,), "later_prior": (2, 3, 4), "additional": tuple(range(5, 14))}
GATE = "MACRO_CHIEF"
NO_FIELDS = dict(RUG_GUARD="rug_no", DEV_WATCHER="holder_no", MIGRATION="migration_no",
                 POSITION_SIZER="size_no", LIQUIDITY_WARDEN="liquidity_no", SNIPER_EXEC="sniper_no",
                 EXIT_MANAGER="exit_no")
GROUPS = (*W.GROUPS, "rug_yes", "mandatory_except_gate")
FEES = set("before_network crosses_with_network inconsistent missing_inputs".split())
CAUSES = set(("positive account_circuit market_data_missing account_capacity order_limits_or_size "
              "skipped_safety skipped_sale skipped_account skipped_chart deferred_votes quote_unavailable "
              "quote_incomplete quote_mismatch quote_age quote_size impact_missing price_input price_recheck "
              "unsupported_route network_fee_missing immediate_loss price_band platform_fee_invalid migration "
              "market_trend impact route_and_impact unknown").split())
QUOTES = set(("skipped_safety skipped_sale skipped_account skipped_chart deferred_votes verified_full "
              "quote_unavailable unknown other_quote_issue").split())
BASE = {"rows", "pools", "cycles", "repeat_reviews", "repeated_pools"}
FULL = set(("first_20m first_pool rug_yes other_required_yes gate_yes gate_no seven_plus ten_plus "
            "stored_approvals route_same_any route_same_all_three route_any_no").split()) | set(NO_FIELDS.values())
RCOUNT = {f"route_no_{i}" for i in range(4)}
ADDITIVE = {"rows"} | FULL | RCOUNT | FEES
PASSIVE = {"other_roster", "reference_or_other"}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def counter(data, span, fee_rows=None):
    need(type(data) is dict and BASE <= data.keys() <= BASE | ADDITIVE, "count fields")
    need(all(W.count(v) for v in data.values()), "nonnegative integer counts")
    c = Counter(data)
    n = c["rows"]
    need(all(v <= n for v in data.values()), "row capacity")
    need((not n or FULL <= data.keys()) and n <= c["pools"] * c["cycles"], "group shape or unique pairs")
    need(n == c["pools"] + c["repeat_reviews"] and
         int(c["repeat_reviews"] > 0) <= c["repeated_pools"] <= min(c["repeat_reviews"], c["pools"]),
         "repeat counts")
    need(c["first_pool"] <= c["pools"] and
         c["first_pool"] <= c["first_20m"] <= c["pools"] * math.ceil(span / 1200), "20-minute spacing")
    need(c["gate_yes"] + c["gate_no"] == n == c["rug_yes"] + c["rug_no"], "risk accounting")
    need(c["stored_approvals"] <= c["ten_plus"] <= c["seven_plus"] and
         c["stored_approvals"] <= min(c["gate_yes"], c["other_required_yes"]), "approval accounting")
    need(sum(c[k] for k in RCOUNT) == n and c["route_any_no"] == n - c["route_no_0"], "route counts")
    need(sum(i * c[f"route_no_{i}"] for i in range(4)) ==
         c["liquidity_no"] + c["sniper_no"] + c["exit_no"], "route negative mass")
    need(c["route_same_all_three"] <= min(c["route_same_any"], c["route_no_3"]) and
         c["route_same_any"] <= min(c["gate_no"], c["route_any_no"]), "shared wording")
    need(c["ten_plus"] + c["route_no_3"] <= n, "ten votes impossible with three route vetoes")
    failures = [c[k] for k in NO_FIELDS.values()]
    need(max(0, n - sum(failures)) <= c["other_required_yes"] <=
         min(n - max(failures), c["seven_plus"], c["route_no_0"]), "required votes")
    if fee_rows is not None:
        need(sum(c[k] for k in FEES) == fee_rows, "5% refusal split")
    return c


def subgroup(outer, inner):
    n = outer["rows"] - inner["rows"]
    need(n >= 0 and all(0 <= outer[k] - inner[k] <= n for k in ADDITIVE | BASE), "nested counts")


def gate_group(data, span):
    need(type(data) is dict and set(data) == {"totals", "gate_no", "by_cause", "quote_state"}, "gate group")
    causes = data["by_cause"]
    need(type(causes) is dict and set(causes) <= CAUSES, "unexpected refusal category")
    parts = {}
    for name, raw in causes.items():
        c = counter(raw, span, raw.get("rows") if name == "immediate_loss" else 0)
        need(c["rows"] and c["gate_yes" if name == "positive" else "gate_no"] == c["rows"],
             "category sign")
        parts[name] = c
    fees = parts.get("immediate_loss", Counter())["rows"]
    total = counter(data["totals"], span, fees)
    refused = counter(data["gate_no"], span, fees)
    subgroup(total, refused)
    need(total["gate_no"] == refused["rows"] and not refused["gate_yes"], "negative subset")
    for name, group in parts.items():
        subgroup(total if name == "positive" else refused, group)
    for k in ADDITIVE:
        need(sum(p[k] for p in parts.values()) == total[k], "category sum " + k)
        need(refused[k] == total[k] - parts.get("positive", Counter())[k], "negative category sum " + k)
    quotes = data["quote_state"]
    need(type(quotes) is dict and set(quotes) <= QUOTES and all(W.count(v) and v > 0 for v in quotes.values())
         and sum(quotes.values()) == total["rows"], "quote-state partition")
    return total, refused, parts


def verify(index, v, f):
    need(W.count(index) and index < 14, "window index")
    a, b = WINDOWS[index]
    span = b - a
    need(type(v) is dict and set(v) == set(W.GROUPS) | {"start", "end", "largest_absence_seconds", "excluded"}
         and (v["start"], v["end"]) == (a, b) and type(v["start"]) is type(v["end"]) is int, "period identity")
    need(type(f) is dict and set(f) == set(GROUPS), "withheld gate classification")
    need(type(v["excluded"]) is dict and set(v["excluded"]) <= W.EXCLUSIONS and
         all(W.count(n) and n > 0 for n in v["excluded"].values()), "exclusion accounting")
    for name in W.GROUPS:
        W.check_group(v[name])
    W.subgroup(v["all"], v["seven"])
    W.subgroup(v["seven"], v["mandatory_except_holder"])
    full = v["all"]
    n = full["rows"]
    need(v["seven"]["histogram"] == [0] * 7 + full["histogram"][7:], "seven-vote histogram")
    need(all(not v["mandatory_except_holder"]["negative"][k] for k in W.SEVEN), "required seven")
    need(W.count(v["largest_absence_seconds"]) and math.ceil(span / (n + 1)) <=
         v["largest_absence_seconds"] <= span, "review absence")
    groups = {label: gate_group(f[label], span) for label in GROUPS}
    for label in W.GROUPS:
        c = groups[label][0]
        g = v[label]
        need((c["rows"], c["cycles"], c["pools"], c["stored_approvals"]) ==
             (g["rows"], g["cycles"], g["pools"], g["stored_approvals"]), "two-report identity")
        need(all(g["negative"][role] == c[k] for role, k in {GATE: "gate_no", **NO_FIELDS}.items()),
             "negative roles")
        need(c["seven_plus"] == sum(g["histogram"][7:]) and c["ten_plus"] == sum(g["histogram"][10:]),
             "seven and ten thresholds")
        need(g["both_veto_yes"] == c["rug_yes"] - groups[label][1]["rug_yes"], "both vetoes")
    allc, refused, parts = groups["all"]
    need(allc["first_pool"] == full["pools"], "period-first flags")
    for larger, smaller in (("all", "seven"), ("all", "rug_yes"), ("seven", "mandatory_except_holder"),
                            ("seven", "mandatory_except_gate"), ("rug_yes", "mandatory_except_holder"),
                            ("rug_yes", "mandatory_except_gate")):
        for field in (0, 1):
            subgroup(groups[larger][field], groups[smaller][field])
        for k, part in groups[smaller][2].items():
            subgroup(groups[larger][2].get(k, Counter()), part)
        for k, c in f[smaller]["quote_state"].items():
            need(c <= f[larger]["quote_state"].get(k, 0), "nested quote states")
    for key, field in (("seven", "seven_plus"), ("rug_yes", "rug_yes"),
                       ("mandatory_except_gate", "other_required_yes")):
        need(groups[key][0]["rows"] == allc[field], "group membership")
        for cause, part in parts.items():
            need(groups[key][2].get(cause, Counter())["rows"] == part[field], "group cause identity")
    other, risk_no, _ = groups["mandatory_except_gate"]
    holder = groups["mandatory_except_holder"][0]
    need(other["other_required_yes"] == other["rows"] and holder["gate_no"] == 0 and
         groups["rug_yes"][0]["gate_yes"] == full["both_veto_yes"], "required and risk groups")
    need(other["gate_yes"] == holder["other_required_yes"] ==
         v["mandatory_except_holder"]["rows"] - v["mandatory_except_holder"]["negative"]["DEV_WATCHER"],
         "all eight required")
    need(other["ten_plus"] - risk_no["ten_plus"] == full["actual_pattern"], "ten with all eight")
    need(all(q[0]["stored_approvals"] == full["stored_approvals"] for q in groups.values()), "approval groups")
    need((full["best_full"] is None) == (other["gate_yes"] == 0), "highest full score")
    regular = bool(n and full["history_consistent"] == n and v["largest_absence_seconds"] <= 180
                   and set(v["excluded"]) <= PASSIVE)
    return dict(index=index, seconds=span, regular=regular, empty=not n, gap=v["largest_absence_seconds"],
                rows=n, histories=full["history_consistent"], seven=allc["seven_plus"], ten=allc["ten_plus"],
                gate_pass=allc["gate_yes"], gate_no=refused["rows"], both_veto=full["both_veto_yes"],
                highest=full["best"], all_eight=other["gate_yes"], actual=full["actual_pattern"],
                approved=full["stored_approvals"], gate_only=risk_no["rows"], gate_only_ten=risk_no["ten_plus"],
                full_quote=f["all"]["quote_state"].get("verified_full", 0), three_route_no=allc["route_no_3"],
                shared_gate_and_three=allc["route_same_all_three"], first_pool=allc["first_pool"],
                repeat_reviews=allc["repeat_reviews"], first_20m=allc["first_20m"],
                causes={k: d["rows"] for k, d in parts.items()}, quotes=dict(f["all"]["quote_state"]))


def fold(slots, indices):
    available = [slots[k] for k in indices if slots[k] is not None]
    skipped = [k for k in indices if slots[k] is None]
    duration = sum(WINDOWS[k][1] - WINDOWS[k][0] for k in indices)
    meta = dict(seconds_planned=duration, seconds_available=sum(v["seconds"] for v in available),
                available=len(available), unavailable=skipped, regular=sum(v["regular"] for v in available),
                empty=sum(v["empty"] for v in available))
    if not available:
        return dict(**meta, totals=None)
    fields = ("rows histories seven ten gate_pass gate_no both_veto all_eight actual approved gate_only "
              "gate_only_ten full_quote three_route_no shared_gate_and_three repeat_reviews first_20m").split()
    counts = {k: sum(v[k] for v in available) for k in fields}
    # Deliberately no daily pools, cycles, first_pool or duration-spanning gap.
    counts["highest"] = max((v["highest"] for v in available if v["highest"] is not None), default=None)
    for name in ("causes", "quotes"):
        counts[name] = dict(sum((Counter(v[name]) for v in available), Counter()))
    return dict(**meta, totals=counts)


def day(items):
    need(type(items) in (tuple, list) and len(items) == len(WINDOWS) == 14, "14 ordered periods required")
    slots = []
    for i, item in enumerate(items):
        need(item is None or type(item) in (tuple, list) and len(item) == 2, "period input")
        slots.append(None if item is None else verify(i, *item))
    return dict(periods=slots, available_only=fold(slots, range(14)),
                strata={name: fold(slots, locs) for name, locs in STRATA.items()})
