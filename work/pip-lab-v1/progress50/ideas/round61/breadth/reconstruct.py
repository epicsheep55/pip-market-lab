"""PIP-433. Read-only replay of PIP-388 choices and a strict D+49 cutoff."""
from collections import deque
from hashlib import sha256
from pathlib import Path
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[3]
PLAN = "progress50/ideas/round61/Plan.md"
AUDIT = "progress50/ideas/round51/breadth/reconstruct.py"
PINS = {
    PLAN: "036125ec1be1746d63de685d5a8964c9dd6177da53c6505b16b1fa7bbe98f994",
    "progress50/ideas/round59/Release.json": "09f63cce64821517ecc59f7d1270107cc8d2c279e23c6274203647d68d0feed3",
    AUDIT: "80f8920170d33c6266458282e71c9a1603f78efaa0e9b9538cab848579512a59",
}


def totals(schedule, start, end):
    clock = {d for d in schedule if start <= d < end}
    named = {d for d in clock if schedule[d]}
    daily = {d for d in clock if d + 25 < end}
    extended = {d for d in clock if d + 49 < end}
    assert daily == {d for d in clock if d + 26 < end}
    assert daily - extended == set(range(end-48, end-24, 6))
    assert clock - extended == set(range(end-48, end, 6))
    assert max(daily) == end - 30 and max(extended) == end - 54
    assert extended < daily and len(clock - daily) == 4
    # R51 compatibility: delayed_eligible here refers to the later scheduled exit.
    return dict(dates=len(clock), blank=len(clock-named), nonblank=len(named),
                prior_eligible=len(named & daily), delayed_eligible=len(named & extended),
                late_nonblank=len(named-extended), late_blank=len(clock-extended-named),
                eligible_hours_changed=len(daily ^ extended),
                eligible_names_changed=len((daily ^ extended) & named),
                moved_entry_and_exit=0, moved_exit_only=len(named & extended))


def main():
    for name, expected in PINS.items():
        path = LAB / name
        assert path == path.resolve() and path.is_relative_to(LAB)
        assert sha256(path.read_bytes()).hexdigest() == expected
    audit = runpy.run_path(str(LAB / AUDIT))
    # Verified PIP-388 release, original rank and choice files, and archive decoders.
    paths, previous, readers = audit["inputs"]()
    dates, labels, feeds = audit["DATES"], audit["LABELS"], audit["FEEDS"]
    start, reset, end = audit["START"], audit["RESET"], audit["END"]
    stamp, match = audit["stamp"], audit["match"]
    assert dates == range(start, end, 6) and len(dates) == 1948 and dates[-488] == reset
    assert labels == range((start-168)*3600, dates[-1]*3600, 3600)
    assert len(labels) == previous["hours_per_symbol"] == 11850
    ranks, choices = sha256(), sha256()
    schedule, counts = {}, {}
    with paths["Ranks.csv"].open("rb") as fp:
        match(fp, ranks, ("feed","decision","rising","down_hours",*audit["SYMS"],"maximum","ties","winner"))
        for feed in feeds:
            book = audit["closes"](feed, readers)
            block, saved = deque(maxlen=168), {}
            for label, row in zip(labels, zip(*book, strict=True), strict=True):
                block.append(row)
                d = label // 3600 + 1
                if d in dates:
                    assert len(block) == 168 and label == (d-1)*3600
                    result = audit["signature"](block)
                    match(fp, ranks, (feed, stamp(d), *result))
                    saved[d] = result[-1]
            del book, block
            assert list(saved) == list(dates)
            schedule[feed] = saved
            for label, first in (("full", start), ("restart", reset)):
                key = feed + "|" + label
                counts[key] = totals(saved, first, end)
                assert counts[key]["nonblank"] == previous["counts"][key]["reasons"]["chosen"]
        assert not fp.read(1)
    with paths["Choices.csv"].open("rb") as fp:
        match(fp, choices, ("decision","kucoin","binance"))
        for d in dates:
            match(fp, choices, (stamp(d), *(schedule[f][d] for f in feeds)))
        assert not fp.read(1)
    regenerated = {"Ranks.csv": ranks.hexdigest(), "Choices.csv": choices.hexdigest()}
    assert regenerated == previous["files"]
    eligible = [d for d in dates if d+49 < end]
    last, early = max(eligible), min(set(dates)-set(eligible))
    assert last+49 < end <= early+49 and early-last == 6
    return dict(inputs={**audit["PINS"], **PINS}, program=sha256(Path(__file__).read_bytes()).hexdigest(),
                recomputed_equal_to_original=regenerated, rank_rows=len(dates)*2, choice_rows=len(dates),
                hours_per_symbol=len(labels), feed_symbol_hours=2*7*len(labels),
                counts=counts, last_eligible_review=stamp(last), first_ineligible_review=stamp(early),
                exclusive_end=stamp(end), scheduled_exit_hours_after_decision=49,
                missing=0, duplicates=0, ranking_disagreements=0)


if __name__ == "__main__":
    assert __debug__ and sys.version_info[:2] == (3,12)
    assert sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
    print(json.dumps(main(), indent=2, sort_keys=True))
