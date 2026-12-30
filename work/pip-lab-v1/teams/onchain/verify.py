"""One command to verify the offline study and each specialist contribution."""
import argparse
import csv
import io
import json
import subprocess
import sys

import study as s

D = s.HERE
CHECKS = ("study.py", "test_study.py", "signals/check_signals.py",
          "quotes/audit.py", "quotes/test_audit.py", "critic/audit.py", "critic/test_audit.py")


def summary_csv(doc):
    stream = io.StringIO()
    w = csv.writer(stream, lineterminator="\n")
    w.writerow(("screen", "original_starts", "tokens", "two_way_references", "original_seen",
                "original_missing", "too_late", "seen_but_too_late", "eligible", "seen",
                "missing", "rose", "median_gross_pct", "isolated_positive_reuse",
                "isolated_mean_usd_reuse", "isolated_mean_usd_without_best_reuse",
                "isolated_positive_two_deposits", "model_trades", "model_cash_end_usd"))
    for name, item in doc["earlier"]["screens"].items():
        q = item["isolated_mark_cases"]
        w.writerow([name, *(item[k] for k in ("starts", "tokens", "two_way_reference", "observed_before_cut",
                      "missing_before_cut", "tail", "tail_seen", "eligible", "observed", "missing",
                      "gross_positive", "median_gross_pct")), q["reuse"]["positive"], q["reuse"]["mean_usd"],
                    q["reuse"]["mean_without_best_usd"], q["new"]["positive"],
                    item["wallet"]["trades"], item["wallet"]["end_usd"]])
    return stream.getvalue().encode()


def overlap(data):
    # Additional diagnostic after the primary result. No new performance estimate.
    anchors = s.read_anchors(data["anchors"])
    samples, values = s.selections(anchors), s.endpoints(anchors, data["anchors"])
    first_by_time, result = {}, {}
    for minutes in (15, 60):
        first = {x.coin: x for x in samples[minutes, "first"] if x.mature}
        repeats = [x for x in samples[minutes, "repeat"] if x.mature]
        first_repeat = {}
        for x in repeats:
            first_repeat.setdefault(x.coin, x)
        first_by_time[minutes] = {(x.coin, x.cycle): values[x.key] for x in first.values()}
        seen_first = {k for k, x in first.items() if values[x.key] is not None}
        seen_repeat = {x.coin for x in repeats if values[x.key] is not None}
        seen_next = {k for k, x in first_repeat.items() if values[x.key] is not None}
        result[f"{minutes}m"] = dict(with_first_and_repeat=len(first.keys() & first_repeat.keys()),
                              first_and_any_repeat_seen=len(seen_first & seen_repeat),
                              first_and_next_repeat_seen=len(seen_first & seen_next))
    a, b = first_by_time[15], first_by_time[60]
    shared = a.keys() & b.keys()
    result["identical_first_reviews"] = dict(eligible_both=len(shared),
                       seen_both=sum(a[k] is not None and b[k] is not None for k in shared))
    return (json.dumps(result, indent=2)+"\n").encode()


def check(write=False, originals=False):
    for script in CHECKS:
        call = [sys.executable, "-B", str(D / script)]
        if originals and not script.split("/")[-1].startswith("test_"):
            call.append("--originals")
        subprocess.run(call, cwd=(D / script).parent, check=True)
    doc = json.loads((D / "report.json").read_bytes())
    signals = json.loads((D / "signals/counts.json").read_bytes())
    critic = json.loads((D / "critic/audit.json").read_bytes())
    for block, src in zip(doc["later"], signals, strict=True):
        q, p = critic[block["block"]], src["after_common_checks"]
        s.need(block["reviews"] == q["reviews"] == src["reviews"], "review count")
        s.need(block["post_guard_counts"]["joint"] == p["smart_and_volume"]
               == q["aligned"]["smart_and_volume_reviews"], "signal agreement")
        s.need(block["route_clear"] == src["yes"]["risk"] == 0, "risk")
        s.need(block["smart_volume_routes"]["total"] == src["smart_and_volume"], "paired counts")
    for name, blob in (("screens.csv", summary_csv(doc)), ("overlap.json", overlap(s.load()))):
        path = D / name
        if write and not path.exists():
            with path.open("xb") as f:
                f.write(blob)
        s.need(path.read_bytes() == blob, name)
    print("All on-chain replay and audit checks passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--originals", action="store_true")
    parser.add_argument("--write", action="store_true", help="create missing summary and overlap files")
    options = parser.parse_args()
    check(options.write, options.originals)
