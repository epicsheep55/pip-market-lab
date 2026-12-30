"""PIP-412. Reversible navigation metadata. No timeline or market input reader."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import json


HERE = Path(__file__).resolve().parent
PLAN = "7862fe07ecac48cf9b293ebdaa1246dcfa9af7a9a1a1d32a278c8d2aead11d78"


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                      separators=(",", ":")).encode("utf8")


def _local(name, method):
    path = HERE/name/"audit.py"
    if path.resolve()!=path:
        raise ValueError("Unexpected local source")
    return run_path(str(path))[method]


def _id_map(model):
    original = []
    for group in model["groups"]:
        for i in group["indices"]:
            if i!=len(original):
                raise ValueError("Lost or repeated review")
            original.append((group["state"], list(group["changed"]) if i==group["first"] else []))
    if len(original)!=len(model["rows"]):
        raise ValueError("Missing original rows")
    for track in model["tracks"]:
        for group in track["groups"]:
            for i in group["indices"]:
                local = group["state"], group["changed"] if i==group["first"] else []
                if local!=original[i]:
                    raise ValueError("Views disagree")
    return original


def build(model):
    """Build an extra index without shortening, mutating or reclassifying the source."""
    if sha256((HERE/"Plan.md").read_bytes()).hexdigest()!=PLAN:
        raise ValueError("Protocol changed")
    _local("controls","validate")(model)
    source = sha256(canonical(model)).hexdigest()
    rows = model["rows"]
    captions = _id_map(model)
    locations = _local("outliers","links")(rows)
    clocks = _local("months","clocks")
    classify = _local("status","classify")
    describe = _local("fees","topics")
    items = []
    for i, (row, point) in enumerate(zip(rows, locations, strict=True)):
        state, changes = captions[i]
        previous = rows[point["prior"]] if point["prior"] is not None else None
        timing = clocks(previous, row)
        markers = classify(previous, row, changes, point["size_switch"])
        topics = describe(changes, point["size_switch"])
        if "migration_at" in changes and not timing["advanced"] and "freshness" not in topics:
            topics.insert(0, "freshness")
        items.append(dict(i=i, state=state, changed=changes, topics=topics,
                          **point, **timing, **markers))

    backlinks = _local("regimes","annotate")(rows, items)
    for target, earlier in zip(items, backlinks, strict=True):
        target.update(earlier)
    jumps = _local("progress_bars","jumps")(items)
    counts = {name: len(ids) for name, ids in jumps.items()}
    if counts["first"]+counts["repeat"]!=len(rows) or counts["repeat"]!=sum(
        counts[k] for k in ("refresh","material","unverified","unchanged")
    ):
        raise ValueError("Inconsistent denominators")
    if sha256(canonical(model)).hexdigest()!=source:
        raise ValueError("Source mutated")
    return dict(version=1,source_sha256=source,items=items,jumps=jumps,counts=counts)


def verify(model, index):
    """Reject a detached or altered index, retaining both full original views."""
    if type(index) is not dict or canonical(build(model))!=canonical(index):
        raise ValueError("Index and original model disagree")
    _local("calculator","validate")(model,index)
    return True
