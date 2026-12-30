"""Check lot identity and recorded route labels for two sealed RAY rehearsals."""
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "steps/Pair.md": "7cd224c168cea408bb54798d0879109fe6f070840585e13129caa5f949527482",
    "steps/Filter.md": "9d7d846dea7830b2aa6357fed9d31fd41ed4867e7090084fcae20312d8817770",
    "steps/initial.json": "3b269a27853fffb7a643fd5da6829a008828dc052e4990f34f34f6d48d2ecace",
    "steps/back.json": "be0d81b57d70780264bb0307f3f5a8c7f90bfa275c5d6813ea011b89cfe28182",
    "steps/Filtered.json": "a29b5954cc5f924e810f251bd4cd500b37928fcc8116c9d0e04896cab3efda4e",
}


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _units(raw):
    _require(type(raw) is int and raw > 0, "expected positive integer atomic units")
    return raw


def _same_lot(buy, sale):
    return (buy["input_mint"] == sale["output_mint"]
            and buy["output_mint"] == sale["input_mint"]
            and _units(buy["minimum"]) == _units(sale["input_units"]))


def _labels(leg, allowed):
    labels = leg["labels"]
    _require(type(labels) is list and labels and all(type(x) is str and x for x in labels),
             "missing route labels")
    outside = [label for label in labels if label not in allowed]
    _require(leg["allowed_labels"] is (not outside), "label screen disagrees with recorded list")
    return outside


def _other_edges(leg):
    # Preserve the recorded order and split paths. Never invent missing hops.
    paths = leg.get("paths")
    _require(type(paths) is list and paths and len(paths) == len(leg["labels"]),
             "missing or unpaired token paths")
    outside = []
    for edge in paths:
        _require(type(edge) is list and len(edge) == 2
                 and all(role in ("start", "bridge", "end", "other") for role in edge),
                 "unknown token path")
        if "other" in edge:
            outside.append(edge)
    _require(leg["fits_shape"] is (not outside), "token path contradicts recorded screen")
    return outside


def _compare(buy, sale, filtered):
    second, reverse = filtered["purchase"], filtered["sale"]
    allowed = filtered["allowed"]
    _require(buy["input_mint"] and buy["output_mint"] and buy["input_mint"] != buy["output_mint"]
             and (buy["input_mint"], buy["output_mint"]) == (second["input_mint"], second["output_mint"]),
             "purchase assets disagree")
    _require(_units(buy["input_units"]) == _units(second["input_units"]) == 500_000,
             "purchase amounts disagree")
    _require(_same_lot(buy, sale) and _same_lot(second, reverse) and filtered["same_quantity"] is True,
             "sale does not match its own minimum lot and reversed assets")
    _require(all(leg["transaction"] is False for leg in (buy, sale, second, reverse)),
             "only recorded indications are in scope")
    _require(not _labels(buy, allowed) and not _labels(second, allowed) and not _labels(reverse, allowed),
             "unexpected label mismatch")
    blocked = _labels(sale, allowed)
    _require(blocked and "paths" not in sale, "unexpected first sale route evidence")
    _require(not _other_edges(second), "filtered purchase contains another token")
    outside = _other_edges(reverse)
    _require(outside and reverse["screen"] is False, "missing filtered sale path conflict")
    crossed = [_same_lot(buy, reverse), _same_lot(second, sale)]
    _require(not any(crossed), "the recorded crossed lots must differ")
    return {
        "each_buy_usdc_raw": buy["input_units"],
        "first": dict(minimum_ray_raw=buy["minimum"], sale_input_ray_raw=sale["input_units"],
                      excluded_sale_labels=blocked, sale_paths=None),
        "filtered": dict(minimum_ray_raw=second["minimum"], sale_input_ray_raw=reverse["input_units"],
                         excluded_sale_labels=[], outside_sale_edges=outside),
        "first_buy_matches_filtered_sale": crossed[0],
        "filtered_buy_matches_first_sale": crossed[1],
    }


def proof():
    records = {}
    for name, expected in SOURCES.items():
        data = (ROOT / name).read_bytes()
        _require(sha256(data).hexdigest() == expected, "changed sealed source " + name)
        if name.endswith(".json"):
            records[name] = json.loads(data)
    buy, sale, filtered = (records["steps/" + file] for file in ("initial.json", "back.json", "Filtered.json"))
    _require(buy["stage"] == "initial" and sale["stage"] == "back" and buy["parent"] is None
             and sale["parent"] == SOURCES["steps/initial.json"]
             and buy["plan"] == sale["plan"] == SOURCES["steps/Pair.md"]
             and filtered["plan"] == SOURCES["steps/Filter.md"]
             and filtered["record"] == SOURCES["steps/back.json"], "broken exercise references")
    return _compare(buy, sale, filtered)
