"""Read-only verification of the sealed calendar and the screen/review sequence."""
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from hashlib import sha256
import json
from pathlib import Path

STUDY = Path(__file__).resolve().parents[3] / "operator/study"
SEAL = "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8"
ROUNDS = ("Round1.json", "Round2.json", "Round3.json")
ARMS = "ABBABAABABBA"
STEP = 30_000_000


def need(value, why):
    if not value:
        raise ValueError(why)


def unique(items):
    result = dict(items)
    need(len(result) == len(items), "duplicate key")
    return result


def integer(x):
    need(type(x) is int, "noninteger timestamp or ordinal")
    return x


def utc(us):
    value = datetime(1970,1,1,tzinfo=UTC) + timedelta(microseconds=us)
    return value.isoformat(timespec="microseconds").replace("+00:00","Z")


def readings():
    raw = (STUDY / "Seals.json").read_bytes()
    need(sha256(raw).hexdigest() == SEAL, "seal list changed")
    pins = json.loads(raw,object_pairs_hook=unique)
    names = ("Research.json",*ROUNDS,"Observations.json","Detail.json")
    need(set(pins) == set(names), "seal membership")
    data = {}
    for name in names:
        raw = (STUDY / "one" / name).read_bytes()
        need(sha256(raw).hexdigest() == pins[name], "file changed " + name)
        data[name] = json.loads(raw,object_pairs_hook=unique)
    registration, detail = data["Research.json"], data["Detail.json"]
    source = (STUDY / "release.py").read_bytes()
    need(sha256(source).hexdigest() == registration["code"], "source changed")
    previous = pins["Research.json"]
    for name in ROUNDS:
        need(data[name]["previous"] == previous and data[name]["halt"] is None, "round chain")
        previous = pins[name]
    need(detail["terminal"] == previous and detail["halt"] is None, "terminal link")
    return data


def calendar(data):
    register = data["Research.json"]
    sealed, start, cutoff = (integer(register[k]) for k in ("sealed_us","start_us","until_us"))
    need(sealed > 0 and start-sealed == 5_000_000 and cutoff-start == 1_800_000_000, "registration")
    need(integer(register["first"]) == 1 and integer(register["prior_last_scan"]) == 17769
         and register["scheduled"] == list(ARMS), "registered ordinal or schedule")
    obs = data["Observations.json"]
    need(integer(obs["start_us"]) == start and integer(obs["until_us"]) == cutoff, "window mismatch")
    screens = data["Detail.json"]["screens"]
    cycles = obs["cycles"]
    need(len(screens) == len(cycles) == 12, "screen count")
    merged = []
    for r, name in enumerate(ROUNDS):
        block = data[name]["cycles"]
        need([integer(c["position"]) for c in block] == list(range(r*4+1,r*4+5)), "round order")
        merged.extend(block)
    starts, reviews, offsets = [], [], []
    for p,(cycle,round_row,detail) in enumerate(zip(cycles,merged,screens,strict=True),1):
        health = detail["health"]
        need(integer(cycle["position"]) == integer(detail["position"]) == integer(health["position"]) == p,
             "screen order")
        s, v = integer(cycle["screen_us"]), integer(cycle["review_us"])
        need((s,v) == (integer(round_row["screen_us"]),integer(round_row["review_us"])), "round clocks")
        need(start <= s <= v < cutoff, "outside calendar")
        need(not starts or (s > starts[-1] and s >= reviews[-1]), "overlapping screens")
        need(health["state"] == "partial" and health["slots"] == "1,2,3"
             and [integer(row["slot"]) for row in cycle["rows"]] == [1,2,3], "screen shape")
        starts.append(s)
        reviews.append(v)
        offsets.append(s - (start+(p-1)*STEP))
    gaps = [s-v for s,v in zip(starts[1:],reviews[:-1],strict=True)]
    intervals = [b-a for a,b in zip(starts[:-1],starts[1:],strict=True)]
    spans = [v-s for v,s in zip(reviews,starts,strict=True)]
    rounds = [reviews[n+3]-starts[n] for n in (0,4,8)]
    elapsed = reviews[-1] - start
    need(elapsed == offsets[0]+sum(gaps)+sum(spans) == offsets[0]+sum(rounds)+gaps[3]+gaps[7],
         "calendar reconciliation")
    return dict(sealed_utc=utc(sealed), start_utc=utc(start), cutoff_utc=utc(cutoff),
                first_screen_utc=utc(starts[0]), last_review_utc=utc(reviews[-1]),
                registration_to_review_us=reviews[-1]-sealed, start_to_review_us=elapsed,
                remaining_at_review_us=cutoff-reviews[-1], known_partial_screens=len(starts),
                grid_offsets_us=offsets, early_grid_positions=[p for p,x in enumerate(offsets,1) if x < 0],
                consecutive_starts_us=intervals, under_30s_transitions=[
                    [p,p+1] for p,x in enumerate(intervals,1) if x < STEP],
                screen_to_review_us=spans, review_to_next_us=gaps,
                round_spans_us=rounds, between_rounds_us=[gaps[3],gaps[7]],
                within_round_gaps_us=sum(gaps)-gaps[3]-gaps[7])


def controls(data):
    def stamp(d, i, key, value):
        d["Observations.json"]["cycles"][i][key] = value
        d[ROUNDS[i//4]]["cycles"][i%4][key] = value

    start = data["Research.json"]["start_us"]
    def grid(d, shift):
        for i in range(12):
            stamp(d,i,"screen_us",start+i*STEP+shift)

    def reject(change, expected):
        d = deepcopy(data)
        change(d)
        try:
            calendar(d)
        except ValueError as exc:
            need(str(exc) == expected, "wrong rejection reason")
        else:
            raise AssertionError("accepted " + expected)

    reject(lambda d:d[ROUNDS[1]]["cycles"].reverse(), "round order")
    reject(lambda d:d["Detail.json"]["screens"][0].update(position=True), "noninteger timestamp or ordinal")
    reject(lambda d:grid(d,-1), "outside calendar")
    reject(lambda d:stamp(d,11,"review_us",start+1_800_000_000), "outside calendar")
    reject(lambda d:stamp(d,4,"screen_us",d[ROUNDS[0]]["cycles"][-1]["review_us"]-1),
           "overlapping screens")
    d = deepcopy(data)
    grid(d,0)
    stamp(d,4,"screen_us",start+4*STEP-1)
    probe = calendar(d)
    need(probe["early_grid_positions"] == [5] and probe["under_30s_transitions"] == [[4,5]]
         and sum(probe["consecutive_starts_us"]) == 11*STEP, "early interior start hidden")
    return dict(rejected=5, early_grid_alert=probe["early_grid_positions"])


def verify():
    data = readings()
    return dict(sealed_files=6, calendar=calendar(data), synthetic_controls=controls(data))


if __name__ == "__main__":
    print(json.dumps(verify(),sort_keys=True))
