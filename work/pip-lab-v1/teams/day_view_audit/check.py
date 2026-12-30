"""PIP-71 offline cross-check. Reads sealed methods and released aggregates only. Python 3.12."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
DAY = "76d7c7c056d39e135261ecd6106d9db5ef40d53f5d6743f130377cd7d6f9af6e"
LOTS = "879aa4bf47a07a83f8f741f82cf8515c5196b0ab00835b888089457368ee2b79"
SIZE = "42977f943f97585b44521957d9d50aa62199b4094cf00d66991483e0151ba828"
VISITS = "44630ae1539bac431bf395dc45a9111ef59cdc0df5d055e88014216af891814d"
GATE = "088d2799e3ac075ccaf1d4465e7e7daa80a309c9ac282b01bcd7c2b71bd6c785"
COLLECTOR = "6ec83829f6204a34cc8aac010d00afa66accf31cafc75504238aac088127df88"
VALIDATORS = {
    "teams/visit_audit/windows.py": "c32ba946d95ac500f22177762c23d244f53ac3889144b8d0963f75c006902239",
    "teams/day_audit/arithmetic.py": "04ce04f2873c6590df814ebf337c4c682c43783b3fddbb058de76a2aaaf09a72",
    "teams/day_audit/verify.py": "adf03e139a920096eacf7607f8f69716ef4f8e94d60bab713e815a03f65194c5",
    "teams/quote_challenge/verify_aggregate.py": "52a0fb81d774abdbab1a926e3fdf17eeafe7e6aa2ed23e796f9e3639f2410217",
    "teams/sizing_referee/verify.py": "1ffdda9eed95a95480ba2146865ccd790f54926de683febd5146678708608ac6",
}
DAY_METHOD = {k.split("/")[-1]: v for k,v in VALIDATORS.items() if k.startswith("teams/day_audit/")}
SIZE_METHOD = VALIDATORS["teams/sizing_referee/verify.py"]
EARLY_FILES = {
    "visits/window-0.json": "83508d09edaf5764c00b173384a16988dc2520dd60e17647538b774d67c28fae",
    "gate/window-0.json": "33123a5a3abe0542a40d2e90d7fdeb1ee0a076dfb5b9a332bbb523b3eb8c2f66",
    "visits/window-1.json": "f6609985fb3b5039c9ec37559b5745edf1ceb97b6a681fd1361d1f5938f829e4",
    "gate/window-1.json": "e8a5671ad812e0d9ca60609a7354b06dd0ba5177d5dcc5db62c87ff223601a61",
}
MIDNIGHT = int(datetime(2026, 12, 28, tzinfo=UTC).timestamp())
EDGES = [MIDNIGHT + m*60 for m in (-50, -30, 60, 150, 240, 330, 450, 570, 690, 810, 930, 1050, 1170, 1290, 1380)]
DECISIONS = [[a,b] for a,b in zip(EDGES, EDGES[1:])]
PAIRS = [[MIDNIGHT + 5400 + 7200*i, MIDNIGHT + 12600 + 7200*i] for i in range(10)]
BLOCKS = [[a + 1800, b + 1800] for a,b in PAIRS]
EDITIONS = {"5+5+5": (5,5,5), "14+10+10": (14,10,10)}
MISSING = "missing"


def utc(t):
    return datetime.fromtimestamp(t, UTC).isoformat(timespec="seconds").replace("+00:00","Z")


def need(ok, label):
    if not ok:
        raise ValueError(label)


def digest(raw):
    return sha256(raw).hexdigest()


def encode(x):
    return (json.dumps(x, allow_nan=False, sort_keys=True, ensure_ascii=True, separators=(",",":")) + "\n").encode()


def decode(raw):
    def unique(pairs):
        result = dict(pairs)
        need(len(result) == len(pairs), "duplicate JSON key")
        return result
    def invalid(_):
        raise ValueError("nonfinite number")
    return json.loads(raw, object_pairs_hook=unique, parse_constant=invalid)


def exact(actual, expected, context):
    # Canonical encoding distinguishes integer/boolean, null/zero, and ordered arrays.
    need(encode(actual) == encode(expected), context)


def fields(data, names):
    need(type(data) is dict and set(data) == set(names.split()), "unexpected field set " + names)


def hash_format(pin):
    need(type(pin) is str and re.fullmatch("[0-9a-f]{64}", pin), "expected lowercase SHA256")


def disk(name):
    # All paths are internal constants or finite numeric filenames. No caller-supplied path or URL.
    p = LAB / name
    need(p.is_relative_to(LAB) and ".." not in p.parts and p == p.resolve(), "redirected research path")
    if not p.exists():
        return None
    need(p.is_file() and 0 < p.stat().st_size <= 2_000_000, "research file bounds " + name)
    return p.read_bytes()


def seals():
    frozen = {}
    def pin(name, wanted):
        hash_format(wanted)
        data = disk(name)
        need(data and digest(data) == wanted, "changed sealed file " + name)
        frozen[name] = wanted
        return data
    def design(name, wanted):
        raw = pin(name, wanted)
        value = decode(raw)
        need(encode(value) == raw, "design encoding")
        return value
    visits = design("visits/Design.json", VISITS)
    gate = design("teams/gate_causes/Frozen.json", GATE)
    day = design("day/Design.json", DAY)
    lots = design("quote_lots/Design.json", LOTS)
    size = design("screen_size/Design.json", SIZE)
    pin("gate/record.py", COLLECTOR)
    for filename, wanted in VALIDATORS.items():
        pin(filename, wanted)
    for folder, names in (
        ("visits", visits["plan"]["sources"]), ("day", day["method"]["files"]),
        ("quote_lots", lots["design"]["inputs"]), ("screen_size", size["method"]["files"]),
    ):
        for name, wanted in names.items():
            need(re.fullmatch(r"[A-Za-z_]+\.(md|py)", name), "unexpected method path")
            pin(folder + "/" + name, wanted)
    for path, wanted in gate["design"]["sources"].items():
        if path.startswith("work/pip-lab-v1/"):
            pin(path.removeprefix("work/pip-lab-v1/"), wanted)
    exact([visits["plan"]["intervals"], day["method"]["periods"], lots["design"]["clock"], size["method"]["periods"]],
          [DECISIONS[:5], DECISIONS, PAIRS, BLOCKS], "sealed observation clocks")
    exact([gate["design"]["base"], day["method"]["original"], day["method"]["gate"], lots["design"]["parser"],
           lots["design"]["validation"], lots["design"]["guard"], size["method"]["quote_methods"]],
          [VISITS, VISITS, GATE, VISITS, GATE, frozen["day/collect.py"], LOTS], "method dependencies")
    need(EDGES[0] < visits["at"] < EDGES[1] < gate["at"] < day["utc"] < EDGES[2], "exploratory chronology")
    need(lots["at"] < PAIRS[0][0] and size["at"] < BLOCKS[0][0], "prospective study chronology")
    return frozen


def validators():
    pins = seals()
    def tool(path):
        need(path in VALIDATORS, "unapproved validator")
        return SimpleNamespace(**run_path(str(LAB / path)))
    return SimpleNamespace(day=tool("teams/day_audit/verify.py"),
                           lots=tool("teams/quote_challenge/verify_aggregate.py"),
                           size=tool("teams/sizing_referee/verify.py"), pins=pins)


class Sources:
    def __init__(self, synthetic=None):
        self.synthetic = synthetic
        self.used = {}

    def get(self, name):
        return disk(name) if self.synthetic is None else self.synthetic.get(name)

    def missing(self, name):
        return self.get(name) is None

    def read(self, name, pin=None):
        raw = self.get(name)
        need(raw is not None, "missing evidence " + name)
        h = digest(raw)
        if pin is not None:
            hash_format(pin)
            need(h == pin, "mismatched hash " + name)
        if self.synthetic is None and name in EARLY_FILES:
            need(h == EARLY_FILES[name], "historical aggregate changed " + name)
        value = decode(raw)
        if "Audited-" not in name:
            need(encode(value) == raw, "noncanonical release " + name)
        self.used[name] = h
        return value


def ids(body, count, expected):
    need(type(body["ids"]) is list and len(body["ids"]) == count, "wrong window count")
    need(body["pin"] == expected, "wrong study design")
    need(all(type(x) is str for x in body["ids"]), "window identities")
    links = [x for x in body["ids"] if x != MISSING]
    need(len(set(links)) == len(links), "duplicated window identity")
    return body["ids"]


def coverage(clock, values, scans, gap, row="rows"):
    saved = [(i,scan) for i,scan in enumerate(scans) if scan is not None]
    return dict(start=utc(clock[0][0]), end_exclusive=utc(clock[len(values)-1][1]), periods=len(values),
                due=utc(clock[len(values)-1][1] + 30), recorded=len(saved),
                missing=[i for i,h in enumerate(values) if h == MISSING],
                empty=[i for i,s in saved if s[row] == 0],
                observed_seconds=sum(clock[i][1] - clock[i][0] for i,s in saved),
                rows=sum(s[row] for i,s in saved) if saved else None,
                max_within_period_gap=max((s[gap] for i,s in saved), default=None),
                windows=[dict(index=i, start=utc(clock[i][0]), end_exclusive=utc(clock[i][1]),
                              rows=None if s is None else s[row], gap=None if s is None else s[gap])
                         for i,s in enumerate(scans)])


def decision_check(source, checks, n, pin):
    doc = source.read(f"day/Summary-{n}.json", pin)
    values = ids(doc, n, DAY)
    pairs, scans, partial = [], [], []
    for i, ref in enumerate(values):
        if i < 5:
            names = [f"visits/window-{i}.json", f"gate/window-{i}.json"]
        else:
            names = [f"day/reviews-{i:02}.json"]
        if ref == MISSING:
            present = [name for name in names if not source.missing(name)]
            need(len(present) < len(names), "available decision window called missing")
            if present:
                partial.append(i)
            pairs.append(None)
            scans.append(None)
            continue
        if i < 5:
            need(re.fullmatch("[0-9a-f]{64}/[0-9a-f]{64}", ref), "expected visit/gate pair")
            vhash, ghash = ref.split("/")
            v, g = (source.read(name,h) for name,h in zip(names,(vhash,ghash)))
            fields(v,"pin summary")
            fields(g,"source collector index method counts")
            exact([v["pin"],g["source"],g["collector"],g["index"],g["method"]],
                  [VISITS,vhash,COLLECTOR,i,GATE], "visit/gate linkage")
            checks.day.A.W.inspect(v,i)
            pair = (v["summary"], g["counts"])
        else:
            r = source.read(names[0], ref)
            fields(r,"period pin visits counts")
            exact([r["period"],r["pin"]], [i,DAY], "decision identity")
            pair = (r["visits"], r["counts"])
        scans.append(checks.day.A.verify(i, *pair))
        pairs.append(pair)
    need(checks.day.verify(doc, pairs) is True, "decision audit failed")
    kept = [s for s in scans if s is not None]
    audited = source.read(f"day/Audited-{n}.json")
    exact(audited, dict(source=pin, design=DAY, inputs=len(kept), check="independent counts matched",
                        method=DAY_METHOD), "day verification receipt")
    report = coverage(DECISIONS, values, scans, "gap")
    out = doc["complete"]
    exact([doc["through"],out["recorded"],out["missing"],out["observed_seconds"],out["longest_bound"]],
          [DECISIONS[n-1][1],report["recorded"],report["missing"],report["observed_seconds"],report["max_within_period_gap"]],
          "day coverage reconciliation")
    report.update(incomplete_pairs=partial, regular=out["regular"],
                  strata={name: {k:doc[name][k] for k in ("periods","recorded","missing","observed_seconds")}
                          for name in ("initial","underway","prior_followup","additional")})
    report["votes"] = None
    if kept:
        counts = out["totals"]
        full = sum(r["all_eight"] for r in kept)
        no_gate = out["negative"]["MACRO_CHIEF"]
        no_rug = out["negative"]["RUG_GUARD"]
        both_no = no_gate + no_rug - (counts["rows"] - counts["both"])
        need(0 <= both_no <= min(no_gate,no_rug), "two-veto partition")
        need(counts["approved"] <= counts["required"] <= full <= counts["both"] <= counts["rows"],
             "required roles and approvals")
        need(counts["required"] <= counts["ten"] <= counts["rows"], "count-only vote threshold")
        rejected = {k:x for k,x in out["causes"].items() if k != "positive"}
        need(sum(rejected.values()) == no_gate, "chief refusals")
        report["votes"] = dict(rows=counts["rows"], histories=counts["histories"], both_veto_yes=counts["both"],
                               ten_yes_any_roles=counts["ten"], all_eight_yes=full,
                               all_eight_and_ten=counts["required"], approvals=counts["approved"],
                               both_veto_no=both_no, gate_no_rug_yes=no_gate-both_no, rug_no_gate_yes=no_rug-both_no,
                               gate_only_mandatory_no=counts["other_required"],
                               gate_only_mandatory_no_at_ten=counts["other_ten"],
                               primary_gate_refusals=rejected)
    for row,scan in zip(report["windows"], scans):
        row["all_eight_yes"] = None if scan is None else scan["all_eight"]
    return report


def study_blocks(source, doc, kind, count, checks):
    is_lot = kind == "quote_lots"
    pin, clock, stem, key = (LOTS,PAIRS,"Pair","outcome") if is_lot else (SIZE,BLOCKS,"Block","result")
    links = ids(doc, count, pin)
    scans, available = [], []
    for i, ref in enumerate(links):
        path = f"{kind}/{stem}-{i}.json"
        if ref == MISSING:
            need(source.missing(path), "available window marked missing")
            if not is_lot:
                need(source.missing(f"screen_size/Audited-period-{i}.json"), "orphan size audit")
            scans.append(None)
            continue
        period = source.read(path,ref)
        fields(period,"pin index start end " + key)
        exact([period["pin"],period["index"],period["start"],period["end"]], [pin,i,*clock[i]], "period identity")
        result = period[key]
        if is_lot:
            checks.lots.validate(result)
        else:
            size_receipt(source, checks, result, "period", i, ref)
            need(result["scan"]["periods"] == 1, "not a single size window")
        scans.append(result["scan"])
        available.append(result)
    return coverage(clock,links,scans,"period_gap" if is_lot else "gap_ceiling"), available


def quantities(check):
    attempts = check["attempts"]
    c = Counter(check["counts"])
    same = sum(v for k,v in c.items() if k.startswith("same_"))
    smaller = sum(v for k,v in c.items() if k.startswith("smaller_"))
    comparable = same + smaller + c["larger"]
    need(comparable == check["since_record"]["count"] == check["since_request"]["count"],
         "matched timing denominator")
    # Missing or excluded follow-ups do not enter either timing denominator.
    failures = {k:v for k,v in c.items() if not k.startswith(("same_", "smaller_")) and k != "larger"}
    need(attempts == comparable + sum(failures.values()), "inventory partition")
    return dict(attempts=attempts, matched=comparable, larger=c["larger"],
                same=same, smaller_unsold=smaller, unavailable=failures,
                unavailable_count=sum(failures.values()),
                full_outside_budget=c["same_outside"], partial_outside_budget=c["smaller_outside"],
                full_in_budget=same-c["same_outside"], partial_in_budget=smaller-c["smaller_outside"],
                full_bound_in_budget=c["same_bound_covers"]+c["same_bound_unproven"],
                full_bound_positive_before_deposits=c["same_bound_covers"],
                full_assumed_positive_before_deposits=c["same_assumed_covers"],
                smaller_bound_positive_before_deposits=c["smaller_bound_covers"],
                smaller_assumed_positive_before_deposits=c["smaller_assumed_covers"],
                since_decision=check["since_record"], since_request=check["since_request"])


def lots_check(source, checks, n, pin):
    name = f"Total-{n}.json"
    doc = source.read("quote_lots/" + name, pin)
    fields(doc,"periods recorded ids pin missing available")
    report, rows = study_blocks(source, doc, "quote_lots", n, checks)
    summary = checks.lots.combine(rows)
    exact([doc["periods"],doc["recorded"],doc["missing"],doc["available"]],
          [n,report["recorded"],report["missing"],summary], "lot total, extrema or period inventory")
    if source.synthetic is None:
        # Re-read through the original independent release validator as a separate cross-check.
        exact(checks.lots.verify(LAB / "quote_lots", LOTS, name, pin), summary, "independent lot release")
    report["groups"] = None
    report["selection"] = "First hour per pool and period. Groups overlap. Follow-ups are separate."
    if summary is None:
        report["first_hour_reviews"] = report["first_hour_approvals"] = report["approvals"] = None
        return report
    scan = summary["scan"]
    exact([scan["rows"],scan["max_period_gap"]],[report["rows"],report["max_within_period_gap"]],"lot scan")
    report.update(first_hour_reviews=scan["first_hour"], first_hour_approvals=scan["first_approved"],
                  approvals=scan["approved"], groups={})
    for k,g in summary["groups"].items():
        report["groups"][k] = dict(anchors=g["anchors"], history=g["history"],
                                  follow_up_15_30=quantities(g["checks"]["quarter"]),
                                  follow_up_45_55=quantities(g["checks"]["late"]))
    return report


def size_receipt(source, checks, result, scope, i, h):
    expected = checks.size.verify(result) if result is not None else {}
    audited = source.read(f"screen_size/Audited-{scope}-{i}.json")
    exact(audited, dict(method=SIZE, validator=SIZE_METHOD, source=h, counts=expected), "size verification receipt")


def sizing_profile(q):
    par, fixed = Counter(q["parity"]), Counter(q["fixed"])
    # For a bound, usable quote, changed sizes have no transferable reverse quote.
    same = {k:v for k,v in fixed.items() if k.startswith("same_")}
    out = dict(parity=dict(unusable=par["no_target"], changed=par["changed_mark_ok"],
                           unchanged_stop=par["unchanged_stop"], unchanged_possible=par["unchanged_mark_ok"]),
               recorded=dict(no_target=fixed["no_target"],
                             changed=fixed["changed_mark_ok"] + fixed["changed_stop"],
                             changed_stop=fixed["changed_stop"], unchanged=sum(same.values()),
                             unchanged_stop=sum(v for k,v in same.items() if k.startswith("same_low_")),
                             clears_both_returns=sum(v for k,v in same.items() if k.endswith("_yes_yes")),
                             also_clears_ceiling=fixed["same_ok_yes_yes"]))
    p = out["recorded"]
    need(p["changed"]+p["unchanged"]+p["no_target"] == sum(fixed.values()), "fixed amounts")
    return out


def sizing_group(group):
    return dict(anchors=group["anchors"], quote_status=group["availability"], after_exclusions=group["recorded"],
                profiles={k:sizing_profile(v) for k,v in group["profiles"].items()})


def size_check(source, checks, n, pin):
    doc = source.read(f"screen_size/Review-{n}.json", pin)
    fields(doc,"periods available ids pin summary")
    report, rows = study_blocks(source, doc, "screen_size", n, checks)
    summary = checks.size.combine(rows)
    exact([doc["periods"],doc["available"],doc["summary"]],[n,len(rows),summary],"size summary mismatch")
    size_receipt(source, checks, summary, "summary", n, pin)
    report.update(selection="Full two hours per pool and period. Groups and setup assumptions overlap.",
                  groups=None, quoted_by_asset=None, approvals=None)
    if summary is not None:
        scan = summary["scan"]
        exact([scan["rows"],scan["periods"],scan["gap_ceiling"]],
              [report["rows"],report["recorded"],report["max_within_period_gap"]], "size scan")
        report["approvals"] = scan["approvals"]
        for field in ("groups","quoted_by_asset"):
            report[field] = {k:sizing_group(g) for k,g in summary[field].items()}
    return report


def due_time(edition):
    n,l,s = EDITIONS[edition]
    return max(DECISIONS[n-1][1],PAIRS[l-1][1],BLOCKS[s-1][1])+30


def inspect(source, checks, edition, pins, synthetic_time=None):
    need(edition in EDITIONS and len(pins)==3, "specify one exact edition and three summary pins")
    for h in pins:
        hash_format(h)
    need(len(set(pins)) == 3, "summary pin reused")
    synthetic = source.synthetic is not None
    if synthetic:
        need(synthetic_time is not None, "synthetic clock required")
        now = synthetic_time
    else:
        need(synthetic_time is None, "clock override unavailable")
        now = datetime.now(UTC).timestamp()
    due = due_time(edition)
    need(now >= due, "release unavailable before " + utc(due))
    n,l,s = EDITIONS[edition]
    decisions = decision_check(source, checks, n, pins[0])
    quotes = lots_check(source, checks, l, pins[1])
    sizes = size_check(source, checks, s, pins[2])
    if not synthetic:
        need(seals() == checks.pins, "frozen methods changed during verification")
        for rel, proved in source.used.items():
            current = source.get(rel)
            need(current and digest(current) == proved, "release changed during verification " + rel)
    complete = all(x["recorded"] == x["periods"] for x in (decisions,quotes,sizes))
    return dict(study="PIP-71", mode="synthetic controls" if synthetic else "released aggregate review",
                edition=edition, pass_checks=True, all_windows_available=complete, earliest_combined_release=utc(due),
                decisions=decisions, quote_lots=quotes, screen_size=sizes, sources=source.used,
                methods=checks.pins, checker_sha256=digest(Path(__file__).read_bytes()),
                limits=["Groups can overlap. Repeated selections are not independent.",
                        "Gaps are bounded by each recorded period. Longer gaps may cross boundaries.",
                        "No order, fill, profit, account state or trading permission follows from these records."])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("edition", choices=tuple(EDITIONS))
    p.add_argument("day_sha256")
    p.add_argument("lot_sha256")
    p.add_argument("size_sha256")
    p.add_argument("--save",help="optional new receipt filename in teams/day_view_audit")
    args = p.parse_args()
    need(sys.version_info[:2] == (3,12) and __debug__, "Python 3.12 required")
    receipt = inspect(Sources(), validators(), args.edition,
                      (args.day_sha256,args.lot_sha256,args.size_sha256))
    if args.save:
        need(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,62}\.json", args.save) is not None, "invalid receipt name")
        path = HERE / args.save
        need(path == path.resolve() and not path.is_reserved(), "receipt path")
        content = encode(receipt)
        if path.exists():
            need(path.read_bytes() == content, "existing receipt differs")
        else:
            with path.open("xb") as file:
                file.write(content)
        print("PASS", receipt["edition"], "all windows available",receipt["all_windows_available"],
              "receipt",args.save, digest(content))
    else:
        print(encode(receipt).decode(), end="")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, TypeError, KeyError, IndexError, AssertionError, OverflowError) as exc:
        print("FAIL", str(exc), file=sys.stderr)
        raise SystemExit(1)

