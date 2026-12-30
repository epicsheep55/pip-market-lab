"""PIP-444. Deterministic, read-only reproduction. Python 3.12, -B -I -S."""
from copy import deepcopy
from datetime import UTC, datetime
from hashlib import sha256
from importlib.machinery import SourceFileLoader
import importlib.util
import json
from pathlib import Path
import sys


BASE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("pip444", BASE / "guard.py")
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)
FIXTURE_SHA = "50df46fc7c2c2c40cabfbd5c584d713e2f16c6569e5e3395a9caa9b6f6d15b09"
DAY, HOUR = 86_400, 3_600


def ensure(ok, message):
    if not ok:
        raise AssertionError(message)


def file_hash(path):
    ensure(path.is_file() and path.stat().st_size < 2_000_000, str(path))
    return sha256(path.read_bytes()).hexdigest()


def fixture():
    path = BASE / "Fixture.json"
    ensure(file_hash(path) == FIXTURE_SHA, "frozen synthetic design changed")
    return g.strict(path.read_text(encoding="utf-8"))


def synthesize(f):
    """Construct only artificial hourly receipt identities. No price fields."""
    plan, pin = f["plan"], f["plan_pin"]
    rows, days = [], []
    for start in range(plan["first"], plan["end"], DAY):
        for venue in plan["feeds"]:
            for symbol in plan["assets"]:
                hours = []
                for opened in range(start, start + DAY, HOUR):
                    closed = opened + HOUR
                    marker = f"artificial|{venue}|{symbol}|{opened}".encode("ascii")
                    hours.append(dict(feed=venue, asset=symbol, open=opened, close=closed,
                                      published=closed + 5, received=closed + 60,
                                      decision=closed + 300, final=True, revision=1,
                                      digest=sha256(marker).hexdigest(), freeze_id=pin))
                encoded = json.dumps(hours, separators=(",", ":"), sort_keys=True).encode()
                days.append([venue, symbol, start, 1, sha256(encoded).hexdigest()])
                rows.extend(hours)
    original = {"batch": plan["batch"], "plan_pin": pin, "days": days}
    return rows, original


def integrated():
    f = fixture()
    rows, original = synthesize(f)
    original_pin = (BASE / "Receipt.sha256").read_text(encoding="ascii").strip()
    ensure(g.fingerprint(original) == original_pin, "synthetic first receipt drift")
    base = dict(f, original=original, original_pin=original_pin, raw=g.compact(rows))
    control = g.isolate(**base)
    ensure(control == {"synthetic": True, "hourly_records": 2688, "feed_asset_days": 112,
                       "distinct_utc_days": 8, "warmup_hours": 168, "hours_after_warmup": 24,
                       "forward_credit": 0, "authorization": False}, "unexpected control")
    reversed_case = dict(base, raw=g.compact(rows[::-1]),
                         original=deepcopy(original))
    ensure(g.isolate(**reversed_case) == control, "row order changed eligibility")
    failures = {}

    def reject(name, stage, **changes):
        ensure(name not in failures, "duplicate test name")
        try:
            g.isolate(**dict(base, **changes))
        except g.Rejected as error:
            ensure(str(error) == stage, (name, stage, str(error)))
            failures[name] = stage
        else:
            raise AssertionError("accepted " + name)

    def alter(name, stage, **patch):
        changed = rows[:-1] + [dict(rows[-1], **patch)]
        reject(name, stage, raw=g.compact(changed))

    def ledger_case(name, stage, **patch):
        # Independently test the semantics even with a valid pin for this ledger.
        h = dict(base["ledger"], **patch)
        reject(name, stage, ledger=h, ledger_pin=g.fingerprint(h))

    p, h, last = f["plan"], f["ledger"], rows[-1]
    t, u = p["first"], p["end"]
    reject("posthoc_asset_drop", "plan", plan=dict(p, assets=p["assets"][:-1]))
    reject("changed_rule", "plan", plan=dict(p, rule_id="0" * 64))
    reject("backdated_freeze", "plan", plan=dict(p, freeze=p["freeze"] - DAY))
    reject("unrecorded_rejected_attempt", "ledger", ledger=dict(h, prior=[]))
    reject("substituted_original", "original", original=dict(original, days=original["days"][1:]))
    reject("untrusted_snapshot_pin", "original", original_pin="0" * 64)
    reject("earlier_cutoff", "window", asof=u - 1)
    ledger_case("alias_in_warmup", "exposure", exposed=h["exposed"] + [[t-1, t+1]])
    ledger_case("one_second_of_overlap", "exposure", exposed=h["exposed"] + [[u-1, u+1]])
    ledger_case("gap_before_later_exposure", "embargo", exposed=h["exposed"] + [[u, u+1]])
    ledger_case("label_crosses_embargo", "embargo", label_end=t)
    ledger_case("renamed_failed_batch", "lease", prior=h["prior"] + [["old", t, u, "rejected"]])
    ledger_case("reused_name", "lease", prior=[[p["batch"], t-5*DAY, t-4*DAY, "opened"]])
    ledger_case("indirect_tuning", "lineage", graph=dict(h["graph"], **{"stream-b":["tuning"]}))
    ledger_case("unknown_parent", "lineage", graph=dict(h["graph"], **{"stream-b":["missing"]}))
    ledger_case("two_labels_same_origin", "shared_source",
                graph=dict(h["graph"], **{"stream-b":["stream-a"]}))
    ledger_case("orphan_feed", "lineage", graph=dict(h["graph"], **{p["batch"]:g.FEEDS[:1]}))
    for status in ("opened", "rejected", "reserved", "consumed"):
        old = h["prior"][0]
        graph = dict(h["graph"], **{"stream-a":[old[0]], old[0]:[]})
        ledger_case("prior_ancestor_" + status, "lineage", graph=graph, prior=[old[:3] + [status]])
    alter("one_wrong_freeze", "freeze", freeze_id="0" * 64)
    alter("open_final_hour", "hour", final=False)
    alter("subhour", "hour", close=last["close"] - 1)
    alter("unaligned_hour", "hour", open=last["open"] + 1, close=last["close"] + 1)
    alter("late_by_one_second", "arrival", received=last["close"] + 61)
    alter("prepublication_receipt", "arrival", received=last["close"] + 4)
    alter("moving_deadline", "deadline", decision=last["decision"] + 1)
    alter("revised_hour", "revision", revision=2)
    alter("silently_changed_payload", "snapshot", digest="0" * 64)
    alter("valid_but_rewritten_clock", "snapshot", received=last["received"] - 1)
    alter("copied_receipt_other_hour", "copied_receipt", digest=rows[0]["digest"])
    alter("outcome_column", "schema", outcome="forbidden")
    alter("boolean_timestamp", "schema", received=True)
    reject("one_missing_hour", "intraday", raw=g.compact(rows[:-1]))
    reject("missing_feed_day", "coverage", raw=g.compact(rows[:-24]))
    reject("shared_missing_day", "coverage", raw=g.compact(rows[336:]))
    reject("same_count_duplicate", "duplicate", raw=g.compact(rows[:-1] + [rows[0]]))
    reject("duplicate_key", "schema", raw=base["raw"].replace('{"asset":', '{"asset":"X","asset":', 1))
    return {"valid_controls": 2, "control": control, "rejections": len(failures),
            "first_failed_check": failures, "synthetic_original_sha256": original_pin,
            "synthetic_plan_sha256": f["plan_pin"]}


def calendar(inventory, critic):
    """Intersect endpoints arithmetically, independent of hourly set enumeration."""
    def seconds(stamp):
        return int(datetime.fromisoformat(stamp).timestamp())

    a, b, left, right = fixture()["ledger"]["exposed"]
    prior = BASE.parents[1] / "progress50/ideas/round45/residual/05.json"
    meta = g.strict(prior.read_text(encoding="utf-8"))
    for interval, feed in ((a, "binance"), (b, "kucoin")):
        ensure(interval == [seconds(meta[feed][k]) for k in ("first", "end_exclusive")],
               "pinned archive bounds changed")
    ensure(meta["paired_symbols"] == g.ASSETS and meta["venues"] == g.FEEDS,
           "unexpected venue or instrument")
    ensure(left[0] < right[0] < left[1] < right[1] and a[1] < left[0] < b[1] < right[1],
           "detached windows no longer overlap as expected")
    ensure(left[1] - left[0] == right[1] - right[0] == 168 * HOUR
           and left[1] - right[0] == 162 * HOUR, "December receipt lengths")
    baseline = (min(a[1], b[1]) - max(a[0], b[0])) // DAY
    detached = b[1] // DAY - (left[0] + DAY - 1) // DAY
    warmup = (seconds(meta["full"]["first_decision"]) - b[0]) // DAY
    restart = (a[1] - seconds(meta["restart"]["first_decision"])) // DAY
    floor = ((max(x[1] for x in (a, b, left, right)) + DAY - 1) // DAY) * DAY
    lower = datetime.fromtimestamp(floor, UTC).date().isoformat()
    ensure((baseline, warmup, restart, detached) == (494, 7, 122, 7), "calendar totals")
    ensure(baseline + detached == inventory["complete_paired_days_including_warmup_and_detached"]
           and detached == critic["days_with_24_paired_hours"]
           and lower == inventory["first_whole_unseen_day_lower_bound_utc"]
           == critic["first_whole_day_outside_named_bars_utc"] == "2026-12-29",
           "independent endpoints disagree")
    ensure((left[0] - a[1]) // HOUR == inventory["december_binance_gap_hours_per_pair_to_kucoin_end"]
           == critic["december_hours_per_symbol_through_28"]["kucoin_only"] == 477,
           "December gap disagreement")
    ensure(seconds(critic["latest_named_bar_end_exclusive_utc"]) == right[1]
           and seconds(critic["kucoin_end_exclusive_utc"]) == b[1], "unclipped endpoints")
    ensure(critic["certified_unseen_days"] == inventory["unseen_eligible_observed_day_count"] == 0,
           "unsubstantiated unseen credit")
    return {"paired_complete_utc_days_previously_exposed": baseline + detached,
            "initial_warmup_days": warmup, "long_history_days": baseline - warmup,
            "restart_days_inside_long_history": restart, "detached_complete_days": detached,
            "earliest_whole_day_beyond_named_exposure_utc": lower,
            "verified_unseen_calendar_days": 0}


def reconcile_critic(fresh):
    root = BASE / "critic"
    failure = g.strict((root / "First.json").read_text(encoding="utf-8"))
    old = file_hash(BASE / "Failed-v1.py.txt")
    ensure(old == file_hash(root / "Guard.before.txt")
           == failure["pins"]["Guard.before.txt"]
           == "694c8c14e4221f4d332d2eb1ebba7a29e64880cacc08705f7921fd2d4fa1e942",
           "first guard was not preserved")
    ensure(file_hash(root / "probes.py") == failure["pins"]["probes.py"],
           "critic probe changed after first failure")
    failed = failure["failed"]
    ensure(failed == "rejected_batch_ancestor" and failure["observed"][failed] == "synthetic",
           "counterexample was lost")
    expected = dict(failure["observed"], rejected_batch_ancestor="lineage")
    ensure(fresh == expected and len(fresh) == 9, "critic regression mismatch")
    # Reproduce the original failure using only the pinned old source and
    # independently constructed synthetic records, without rewriting any file.
    loader = SourceFileLoader("failed444", str(BASE / "Failed-v1.py.txt"))
    failed_spec = importlib.util.spec_from_loader(loader.name, loader)
    v1 = importlib.util.module_from_spec(failed_spec)
    loader.exec_module(v1)
    probe_spec = importlib.util.spec_from_file_location("crit444", root / "probes.py")
    probes = importlib.util.module_from_spec(probe_spec)
    probe_spec.loader.exec_module(probes)
    f = fixture()
    rows, original = probes.build(f)
    h = f["ledger"]
    prior_name = h["prior"][0][0]
    h["graph"].update({"stream-b":["bridge"], "bridge":[prior_name], prior_name:[]})
    first = v1.isolate(f["plan"], g.compact(rows), h, original,
                       plan_pin=f["plan_pin"], ledger_pin=probes.pin(h),
                       original_pin=probes.pin(original), asof=f["asof"])
    ensure(first["synthetic"] is True and not first["forward_credit"], "failure no longer reproduced")
    return {"original_guard_sha256": old, "v1_false_accept": failed,
            "v2_probes": fresh, "fixed_results": 1, "unchanged_results": 8}


def build():
    ensure(sys.version_info[:2] == (3, 12), "use Python 3.12")
    owners = g.strict((BASE / "Owners.json").read_text(encoding="utf-8"))
    expected = {*g.COMPONENTS, "inventory", "critic", "dataset"}
    ensure(len(owners) == len(expected) == 13 and set(x["id"] for x in owners) == expected,
           "owner list inconsistent")
    for key in ("file", "task"):
        ensure(len({r[key] for r in owners}) == 13, "duplicate assignment")
    for row in owners:
        owner = row["id"]
        proof = {"dataset":"guard.py", "critic":"critic/probes.py"}.get(owner, owner + "/check.py")
        ensure(set(row) == {"id", "task", "file"} and row["file"] == proof
               and file_hash(BASE / proof), "missing owner evidence")
    inventory, independent = (g.load(k).check() for k in ("inventory", "critic"))
    result = {"task": "PIP-444", "lead": "dataset", "independent_critic": "critic",
              "contributors": len(owners), "decision": "HOLD",
              "disproof": "December 28 contains three previously exposed Binance hours. Earlier gaps are missing or already seen on KuCoin.",
              "next_test": "Compare a separately frozen future candidate with independent original receipts and a complete access and failed-attempt ledger, before any outcomes are opened.",
              "paper_sales": 0, "forward_credit": 0, "new_market_observations": 0,
              "priced_strategies": 0, "authorization": False,
              "calendar": calendar(inventory, independent), "inventory": inventory,
              "independent_calendar": independent, "integration": integrated(),
              "counterexample": reconcile_critic(independent["synthetic_integration"]),
              "components": {k: v.check() for k, v in g.CHECKS.items()}}
    files = sorted(p for p in BASE.rglob("*") if p.is_file() and p != BASE / "Result.json"
                   and "__pycache__" not in p.parts)
    result["proof_sha256"] = {p.relative_to(BASE).as_posix(): file_hash(p) for p in files}
    ensure({"Review.md", "critic/Critique.md", "verify.py"}.issubset(result["proof_sha256"]),
           "missing handoff")
    return result


if __name__ == "__main__":
    saved = g.strict((BASE / "Result.json").read_text(encoding="utf-8"))
    ensure(g.compact(saved) == g.compact(build()), "PIP-444 receipt mismatch")
    print("PIP-444 PASS | 13 contributors | 501 exposed paired days | 0 verified unseen days | "
          f"{saved['integration']['rejections']} integrated rejections | 9 critic probes | HOLD")
