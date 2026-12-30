"""Count the false matches from ignoring review identity. Return anonymous keys only."""
from hashlib import sha256
import json
from pathlib import Path


def check():
    folder = Path(__file__).resolve().parents[3] / "operator/study"

    def load(path, digest):
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("Study changed")
        return json.loads(raw)

    pins = load(folder / "Seals.json", "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8")
    observations, detail = (load(folder / "one" / name, pins[name])
                            for name in ("Observations.json", "Detail.json"))
    diag = {(d["position"], d["slot"]): d for d in detail["diagnostics"]}
    assigned, same, later = {}, {}, {}
    for cycle in observations["cycles"]:
        for row in cycle["rows"]:
            key = cycle["position"], row["slot"]
            pair = row["coin"], row["pool"]
            d = diag.pop(key)
            if d["reason"] == "assigned":
                assert pair not in assigned and {r for r, v in d["votes"].items() if v} == {"RUG_GUARD","MIGRATION"}
                assigned[pair] = (key, row["amount"], d["target_8"])
            if pair not in assigned or d["chart_ready"] is not True:
                continue
            first, amount, label = assigned[pair]
            if first == key:
                same[pair] = key
            else:
                assert first < key and d["reason"] == "repeat" and not any(d["votes"].values())
                assert (amount, row["amount"], label, d["target_8"]) == (750000,500000,600000,400000)
                later.setdefault(pair, []).append(list(key))
    assert not diag
    grouped = same.keys() | later.keys()
    return dict(valid_distinct=len(same), incorrect_distinct=len(grouped),
                invalid_later_links=sum(map(len, later.values())),
                extra_market_links=sum(len(later[k]) for k in grouped - same.keys()),
                all_later_off_size=True,
                witnesses=[dict(pair=list(pair), original=list(assigned[pair][0]),
                                original_chart=pair in same, later_charts=later.get(pair, []))
                           for pair in sorted(grouped)])


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
