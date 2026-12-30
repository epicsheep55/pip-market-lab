"""Verify the derived grids without reading the historical pool projections again."""
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay as reader
from score import P, BASE, FLOOR


def load(name):
    return json.loads((HERE / name).read_bytes())


def grids(sample, report):
    blob = gzip.decompress((HERE / f"Grid-{sample}.csv.gz").read_bytes())
    assert reader.sha(blob) == report["csv_sha256"]
    out = defaultdict(list)
    for item in csv.DictReader(io.StringIO(blob.decode("ascii"))):
        assert item["sample"] == sample
        table = out[int(item["rank"]), item["reserves"]]
        assert int(item["cut_bps"]) == len(table)
        before, after = item["before_network_micro"], item["after_network_micro"]
        if item["state"] == "priced":
            before, after = int(before), int(after)
            assert before > 0 and before - after == 2 * report["funding"]["network_leg"]
        else:
            assert before == after == ""
            before = after = None
        table.append((item["state"], before, after))
    assert len(out) == 6 and all(len(table) == 10000 for table in out.values())
    return out


def summarize():
    original = load("Replay.json")
    assert original["seal"] == reader.bind()
    independent, critique = load("independent/Review-1.json"), load("critic/Review.json")
    secondary = load("independent/Rounded.json")
    earlier = json.loads((BASE / "Supplement.json").read_bytes())["results"]
    rows, accepted, old_screen, counts = [], [], [], Counter()
    for sample in ("opening", "late"):
        interval = original["intervals"][sample]
        audit = independent["windows"][sample]
        controls = critique["results"][sample]
        fee = interval["funding"]["network_leg"]
        screen = FLOOR + 200 * ((fee + 99) // 100)
        assert all(x["rounded_screen"] == screen for x in earlier[sample]["immediate"])
        assert interval["funding"]["funding_both"] == audit["funding"]["dated_costs"]["5080"]["initial_with_both"]
        assert interval["funding"]["provisional_minimum"] == controls["minimum_arithmetic"]["preliminary"]
        money = grids(sample, interval)
        for condition in interval["results"]:
            rank, state = condition["rank"], condition["reserves"]
            reference = audit["reviews"][f"{rank}_{state}"]
            table = money[rank, state]
            digest = hashlib.sha256()
            for entry in table:
                digest.update((json.dumps(entry, separators=(",", ":")) + "\n").encode())
            assert digest.hexdigest() == condition["review_sha256"]
            counts.update(row[0] for row in table)
            valid = {k for k, (_, _, got) in enumerate(table) if got is not None and got >= FLOOR}
            old = {k for k, (_, gross, _) in enumerate(table) if gross is not None and gross >= screen}
            accepted.append(valid)
            old_screen.append(old)
            last, last_old = max(valid), max(old)
            assert sorted(valid) == list(range(last + 1)) and sorted(old) == list(range(last_old + 1))
            assert last == reference["highest_passing_bps"] and len(valid) == reference["pass_count"]
            screen_record = secondary["groups"][f"{sample}_{rank}_{state}"]
            assert screen_record["highest"] == last_old
            assert (table[last_old][1], table[last_old + 1][1]) == (
                screen_record["at_last"], screen_record["at_next"])
            assert all(net is None or net < P for _, _, net in table)
            total_fixed = fee * 2
            breakdown = dict(venue_and_rounding=P - table[0][1],
                             both_conversions=table[0][1] - table[75][1],
                             network=total_fixed, shortfall=FLOOR - table[75][2])
            assert breakdown == reference["at_75"]
            assert sum(breakdown[k] for k in ("venue_and_rounding", "both_conversions", "network")) == (
                P - FLOOR + breakdown["shortfall"])
            asym = condition["asymmetric"]
            bound = next(x for x in controls["zero_sale_reduction_only"]
                         if x["rank"] == rank and x["treatment"] == state)
            sale = asym["improve_sale_only"]
            assert bound["gross_low"] <= sale[1] <= bound["gross_high"]
            assert all(s[0] == "priced" and s[1] - s[2] == total_fixed for s in asym.values())
            rows.append(dict(
                interval=sample, rank=rank, reserves=state, max_bps_per_side=last,
                improvement_from_75_bps=75-last,
                net_at_limit=table[last][2], net_one_bp_worse=table[last+1][2],
                net_at_0=table[0][2], net_at_48=table[48][2], net_at_49=table[49][2],
                net_at_65=table[65][2], net_at_75=table[75][2], net_at_150=table[150][2],
                gross_at_75=table[75][1], **breakdown,
                net_if_buy_only_zero=asym["improve_buy_only"][2], net_if_sale_only_zero=sale[2],
                historical_rounded_floor=screen, historical_screen_max_bps=last_old,
                gross_at_screen_limit=table[last_old][1], gross_next=table[last_old+1][1],
                priced=sum(item[0] == "priced" for item in table),
                unavailable=sum(item[0] != "priced" for item in table)))
    common, rounded = set.intersection(*accepted), set.intersection(*old_screen)
    assert max(common) == independent["common_last"] and counts == independent["status"]
    assert max(rounded) == secondary["common_limit"]
    assert all(accepted[i] == accepted[i + 1] for i in range(0, len(rows), 2))
    scan = {i: sum(i in s for s in accepted[::2]) for i in (0, 46, 47, 48, 49, 62, 63, 65, 67, 68, 69, 75, 150)}
    assert all(2 * scan[int(k)] == v for k, v in independent["modeled_pass_counts_out_of_12"].items())
    stream = io.StringIO()
    output = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    output.writeheader()
    output.writerows(rows)
    data = stream.getvalue().encode()
    files = ("Plan.md", "Seal.json", "Replay.json", "Grid-late.csv.gz", "Grid-opening.csv.gz",
             "Screen.md", "verify.py", "independent/Review-1.json", "independent/Rounded.json",
             "independent/Controls.json", "critic/Review.json",
             "critic/Checks.json")
    summary = dict(
        task="PIP-181", date="2026-12-28 UTC", starting_cash_micro=8_000_000, admitted=0,
        modeled_receipt_only=True, verified_route_minimum=None, realized_gain=None,
        opportunity_count=6, statuses=counts, scenarios=sum(counts.values()), anchors=independent["anchors"],
        gross_floor_micro={s: x["funding"]["gross_floor"] for s, x in original["intervals"].items()},
        common_max_bps=max(common), required_improvement_bps=75-max(common),
        best_net_at_zero_micro=max(row["net_at_0"] for row in rows),
        worst_net_at_zero_micro=min(row["net_at_0"] for row in rows),
        passes_out_of_six_both_treatments=scan,
        post_score_rounded_screen_common_max_bps=max(rounded),
        matched_one_leg_bounds=len(rows),
        sha256={**{name: reader.sha((HERE / name).read_bytes()) for name in files},
                "Boundaries.csv": reader.sha(data)})
    return {"Boundaries.csv": data, "Receipt.json": reader.encoded(summary)}


def main():
    if (sys.argv[1:] not in ([], ["--record"]) or not sys.flags.isolated
            or not sys.dont_write_bytecode or not sys.flags.no_site or not __debug__
            or sys.version_info[:2] != (3, 12)):
        raise SystemExit("Use Python 3.12 with -I -S -B")
    for path, *args in (("independent/synthetic.py",), ("independent/audit.py", "--verify", "1"),
                        ("independent/rounded.py",), ("independent/controls.py",),
                        ("critic/review.py",), ("critic/test_costs.py",)):
        proc = subprocess.run([sys.executable, "-I", "-S", "-B", str(HERE / path), *args],
                              capture_output=True)
        if proc.returncode:
            raise SystemExit("Check failed in " + path)
    files = summarize()
    if sys.argv[1:]:
        assert not any((HERE / name).exists() for name in files)
        for name, content in files.items():
            with (HERE / name).open("xb") as out:
                out.write(content)
    for name, content in files.items():
        assert (HERE / name).read_bytes() == content
    print("Verified 120,000 grid rows, 24 anchors, both reserve treatments, funding and one-sided controls.")


if __name__ == "__main__":
    main()
