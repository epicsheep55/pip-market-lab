"""Bounded verification of the two timestamps on the twelve released summaries."""

from decimal import Decimal
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
OPERATOR = HERE.parents[2] / "operator"


def check(screens):
    expected = list(range(17738, 17750))
    if [r["cycle"] for r in screens] != expected:
        raise ValueError("incorrect released sequence")
    publication = [Decimal(str(row["at"])) for row in screens]
    observation = [Decimal(row["counts"]["now_ms"]) / 1000 for row in screens]
    # The observer rounds up. Its underlying time exceeds the reported time
    # minus one millisecond and is no later than the reported time.
    ms = Decimal("0.001")
    for i in range(12):
        if observation[i] - ms < publication[i]:
            raise ValueError("uncertain publication before observation")
        if i < 11 and observation[i] >= publication[i + 1]:
            raise ValueError("observation reaches next publication")
    intervals = {
        "publication_gap_s": [b - a for a, b in zip(publication, publication[1:])],
        "observation_gap_s": [b - a for a, b in zip(observation, observation[1:])],
        "rounded_delay_s": [b - a for a, b in zip(publication, observation)],
        "margin_s": [b - a for a, b in zip(observation, publication[1:])],
    }
    ranges = {name: [str(min(values)), str(max(values))] for name, values in intervals.items()}
    expected_ranges = {"publication_gap_s": ["21.8432477", "40.3641283"],
                       "observation_gap_s": ["21.760", "40.466"],
                       "rounded_delay_s": ["0.0419436", "1.2898336"],
                       "margin_s": ["20.9472812", "39.5700335"]}
    if ranges != expected_ranges:
        raise ValueError("released time range drift")
    return {"observed": 12, "transitions": 11, **ranges}


def verify():
    def read(relative):
        with (OPERATOR / relative).open("rb") as f:
            raw = f.read(16385)
        if len(raw) > 16384:
            raise ValueError("summary too large")
        return json.loads(raw)
    rows = [read(f"screens/{n}.json") for n in range(17738, 17750)]
    verify_sequence = runpy.run_path(str(HERE / "check.py"))["check"]
    sequence = verify_sequence(read("First.json"), read("ready.json"), rows)
    if not sequence["complete_sequence"] or sequence["first_count"] != 1 or sequence["worker_count_discrepancies"]:
        raise ValueError("incomplete release")
    return check(rows)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
