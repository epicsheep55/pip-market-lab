"""Checks mutations and arithmetic using only windows 0, 1 and 2. Later indexes are in-memory copies."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify as q


def equal(left, right):
    if left != right:
        raise ValueError("unexpected comparison result")


def mutations(data):
    bad = [
        ("period shifted", 0, "summary.start", 1798414201),
        ("role total changed", 0, "summary.all.negative.TG_SCANNER", 1),
        ("best altered", 0, "summary.all.best", 9),
        ("stored approvals exceed pattern", 0, "summary.all.stored_approvals", 2),
        ("single vote counted as boolean", 0, "summary.all.actual_pattern", True),
        ("fictional new ceiling", 0, "summary.all.new_ceiling", 7),
        ("inconsistent first group", 0, "summary.mandatory_except_holder.both_veto_yes", 15),
        ("substituted visit digest", 1, "window", "0"*64),
        ("reason count changed", 1, "subsets.all.X_SENTIMENT.no_pair", 0),
        ("incomplete waits double counted", 1, "subsets.all.narrow_by_role.DEV_WATCHER", 98),
        ("narrow exceeds optimistic", 1, "subsets.all.counts.additional_narrow", 7),
        ("missing-role count", 1, "subsets.all.new_bound_by_number_of_missing_roles.1", 2),
        ("gate output misindexed", 2, "index", 0),
        ("wrong gate collector", 2, "collector", "1"*64),
        ("nonadditive cause total", 2, "counts.all.by_cause.skipped_safety.first_20m", 0),
        ("wrong route overlap", 2, "counts.all.totals.route_same_all_three", 525),
        ("fee allocated to safety", 2, "counts.all.by_cause.skipped_safety.before_network", 1),
        ("changed state", 2, "counts.all.quote_state.other_quote_issue", 88),
        ("counted repeats as pools", 2, "counts.all.totals.pools", 540),
        ("gate as independent approval", 2, "counts.all.totals.stored_approvals", 16),
        ("invalid venue history", 3, "groups.direct.clean", 0),
        ("wrong direct pin", 4, "split", "0"*64),
        ("contradictory direct migration", 4, "counts.verified", 1),
        ("impossible only-size count", 4, "counts.only_size", 1),
        ("direct denominator drift", 4, "counts.rows", 1),
        ("changed independent copy", 5, "groups.wrapped.bound", 41),
        ("claimed extra checked field", 5, "checked_public_fields", 140),
        ("tally approval mismatch", 5, "diagnostics.wrapped.ten_and_mandatory", 0),
        ("counted first twice", 5, "diagnostics.direct.first", 2),
        ("swapped chain linkage", 6, "period", 2),
        ("invented slot pressure", 6, "out.extra_slots", 2),
        ("strict exceeds any", 6, "out.others.strict_chain", 21),
        ("focus terminal without start", 6, "out.focus.approval", 1),
        ("overlap double count", 6, "out.focus.overlap", 17),
        ("reappearance undercount", 6, "out.others.reappeared", 0),
    ]
    failures = {}
    for name, file_index, path, value in bad:
        docs, hashes = deepcopy(data[1])
        obj = docs[file_index]
        *parents, key = path.split(".")
        for part in parents:
            obj = obj[part]
        if key in obj and type(obj[key]) is type(value) and obj[key] == value:
            raise ValueError("unchanged fixture " + name)
        obj[key] = value
        try:
            # Intentionally test the arithmetic downstream of the independent manifest lock.
            q.verify(1, docs, hashes)
        except ValueError as e:
            failures[name] = str(e)
        else:
            raise ValueError("mutation accepted " + name)
    return failures


def synthetic_clone(original, i):
    # In-memory copies exercise future lengths without reading, creating or substituting releases.
    docs, _ = deepcopy(original)
    docs[0]["summary"].update(start=1798414200 + (i-1)*5400, end=1798414200 + i*5400)
    v = q.digest(docs[0])
    docs[1].update(period=i, window=v)
    docs[2].update(index=i, source=v)
    docs[3].update(index=i, source=v)
    s = q.digest(docs[3])
    docs[4].update(index=i, split=s)
    docs[5].update(index=i, source=v, operator=s)
    docs[6].update(period=i, source=v)
    return docs, {p.format(i): q.digest(doc) for p, doc in zip(q.PATHS, docs)}


def recombine(data):
    extended = data + [synthetic_clone(data[1], 3), synthetic_clone(data[2], 4)]
    with patch.object(q, "load", side_effect=lambda i: deepcopy(extended[i])):
        for n, row_count, seven, approvals, direct, covers in [(3, 1071, 39, 4, 3, 38),
                                                                 (4, 1611, 68, 5, 5, 57),
                                                                 (5, 2142, 78, 8, 6, 76)]:
            doc = q.run(n)
            later = doc["later_descriptive"]
            equal(doc["aggregate_files"], 7*n - 1)
            equal(doc["initial"]["reviews"], 120)
            equal(doc["initial"]["best"], 9)
            equal(doc["initial"]["stored_approvals"], 0)
            equal(doc["initial"]["gate"]["no"], 113)
            equal(later["reviews"], row_count)
            equal(later["seven_plus"], seven)
            equal(later["stored_approvals"], approvals)
            equal(later["best"], 10)
            equal(later["venues"]["direct"]["reviews"], direct)
            equal(later["followup"]["others"]["strict_chain"], covers)
            equal(q.run(n, doc["manifest_sha256"])["external_manifest_checked"], True)
        for index in (1, 4):
            bad = deepcopy(extended)
            bad[index][1][q.PATHS[2].format(index)] = "0"*64
            with patch.object(q, "load", side_effect=lambda i: deepcopy(bad[i])):
                try:
                    q.run(5, doc["manifest_sha256"])
                except ValueError:
                    pass
                else:
                    raise ValueError("changed input digest accepted")


def counterexamples(data):
    docs, hashes = deepcopy(data[1])
    # A label saying a *different* pool does not exhaust the non-verified category.
    docs[4]["counts"]["different"] = 1
    result = q.summarize([q.verify(1, docs, hashes)])
    equal(result["direct_migration"]["unclassified"], 1)
    # A coordinated change of the two bound columns can evade public marginal checks.
    docs, hashes = deepcopy(data[1])
    for j in (3, 5):
        docs[j]["groups"]["wrapped"]["bound"] -= 1
    docs[5]["diagnostics"]["wrapped"]["clean_and_bound"] -= 1
    docs[4]["split"] = docs[5]["operator"] = hashes[q.PATHS[3].format(1)] = q.digest(docs[3])
    changed = q.summarize([q.verify(1, docs, hashes)])
    equal(changed["venues"]["wrapped"]["bound"], 15)
    return dict(unclassified_direct_example=1, original_bound=16, coherent_alternative_bound=15,
                interpretation="Aggregate constraints permit both. An independent input pin distinguishes the files.")


def evidence(name, obj):
    output = HERE / name
    raw = (json.dumps(obj, sort_keys=True, indent=2) + "\n").encode("ascii")
    if not output.exists():
        with output.open("xb") as f:
            f.write(raw)
    equal(output.read_bytes(), raw)
    return sha256(raw).hexdigest()


if __name__ == "__main__":
    q.check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
            sys.version_info[:2] == (3, 12), "Python 3.12 -I -B -S required")
    data = [q.load(i) for i in range(3)]
    report = q.run(3, q.PREFIX, True)
    later = report["later_descriptive"]
    equal(later["gate"]["no"], 1047)
    equal(later["direct_migration"]["different"], 3)
    equal(later["gate"]["no_causes_seven"], {"skipped_chart": 5, "impact": 7, "price_band": 3})
    equal(later["gate"]["no_causes"]["skipped_safety"], 457)
    equal(later["gate"]["quote_states"]["skipped_safety"], 466)
    equal(later["seven_all_three_wait"], 5)
    equal(later["followup"]["focus"]["starts"], 0)
    equal(later["followup"]["focus"]["overlap"], 15)
    equal(later["optimistic_by_waiting_count"], {"1": 4, "3": 5})
    failures = mutations(data)
    recombine(data)
    alternatives = counterexamples(data)
    receipt = dict(summary_sha256=evidence("Released-3.json", report), inputs=report["manifest_sha256"],
                   tests={k: sha256((HERE / k).read_bytes()).hexdigest() for k in ["challenge.py", "verify.py"]},
                   rejected=len(failures), mutations=failures, alternatives=alternatives,
                   synthetic_only_lengths=[4, 5], released_indexes=[0, 1, 2], python=sys.version.split()[0])
    print(len(failures), "mutations rejected", evidence("Challenge.json", receipt))
