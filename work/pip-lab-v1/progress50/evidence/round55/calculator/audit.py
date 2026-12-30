"""PIP-412 independent verifier. Takes only a supplied model and its index."""
from decimal import Decimal, localcontext
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path


# Keep the original source contract. No dependency on the new index builder.
_feed = run_path(str(Path(__file__).resolve().parents[2] / "round49" / "feed.py"))
_observed = ("dex confirmed source same_mint same_pool covered migration rug macro "
             "veto quote route_also exit_skipped quote_reason macro_reason inferred "
             "base impact_kind band side migration_at").split()
_money = "fee amount back threshold ceiling".split()
_fields = {
    "freshness": {"freshness"},
    "approval": set("migration rug macro veto".split()),
    "sizing": set(_money + ["principal"]),
    "route": set("quote quote_reason macro_reason inferred route_also exit_skipped".split()),
    "safety": set("impact_kind band source dex same_mint same_pool base side confirmed covered".split()),
}
_names = ("all first repeat refresh material unverified unchanged unknown gap usable "
          "approved size_switch freshness approval sizing route safety other").split()


def _same(a, b, path):
    # Avoid True == 1, 1.0 == 1, and tuple-to-list conversion via JSON.
    if type(a) is not type(b):
        raise ValueError(f"wrong type at {path}")
    if type(b) is dict:
        if a.keys() != b.keys() or any(type(k) is not str for k in a):
            raise ValueError(f"wrong fields at {path}")
        for k in b:
            _same(a[k], b[k], f"{path}.{k}")
    elif type(b) is list:
        if len(a) != len(b):
            raise ValueError(f"wrong length at {path}")
        for i, (x, y) in enumerate(zip(a, b)):
            _same(x, y, f"{path}[{i}]")
    elif a != b:
        raise ValueError(f"mismatch at {path}")


def _expand(groups):
    for g in groups:
        prior = g["prior"]
        for position, i in enumerate(g["indices"]):
            yield i, (prior, g["changed"] if not position else [], g["state"])
            prior = i


def _duration(later, earlier):
    if later is None or earlier is None:
        return None
    # The accepted source domain spans subnormal floats to 16-digit integers.
    with localcontext() as ctx:
        ctx.prec = 400
        return Decimal(str(later)) - Decimal(str(earlier))


def _text(x):
    if x is None:
        return None
    s = format(x, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def _topics(changes, switched, advanced):
    fields = set(changes)
    if switched:
        fields.add("principal")
    if "migration_at" in fields:
        fields.remove("migration_at")
        if not advanced:
            fields.add("freshness")
    labels = []
    for label, names in _fields.items():
        if fields.intersection(names):
            labels.append(label)
            fields.difference_update(names)
    if fields:
        labels.append("other")
    return labels


def _reconstruct(model):
    if type(model) is not dict or "rows" not in model:
        raise ValueError("missing source")
    rows = model["rows"]
    _same(model, _feed["build"](rows), "source")
    wire = json.dumps(model, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")
    global_view = dict(_expand(model["groups"]))
    by_key = {(t["asset"], t["pool"], t["principal"]): dict(_expand(t["groups"]))
              for t in model["tracks"]}
    items = []
    latest, market, last_change, last_material = {}, {}, {}, {}
    for i, row in enumerate(rows):
        pair = row["asset"], row["pool"]
        key = (*pair, row["principal"])
        p, m = latest.get(key), market.get(pair)
        switched = m is not None and rows[m]["principal"] != row["principal"]
        at, evidence = row["at"], row["migration_at"]
        age_s = _duration(at, evidence)
        age = ("unknown" if age_s is None or age_s < 0 else
               "fresh" if age_s <= 90 else "stale")
        flags = _feed["STATUS"]["flags"](row, age)
        unknown = flags["unknown"] or not flags["verified"]
        usable, approved = flags["usable"], flags["approved"]
        elapsed = missed = None
        advanced = gap = False
        changes = []
        if p is not None:
            previous = rows[p]
            elapsed = _duration(at, previous["at"])
            missed = row["cycle"] - previous["cycle"] - 1
            gap = missed > 0 or elapsed > 120
            delta = _duration(evidence, previous["migration_at"])
            advanced = delta is not None and delta > 0
            for name in _observed + ["freshness"] + _money:
                if name == "freshness":
                    a, b = items[p]["age"], age
                else:
                    a, b = previous[name], row[name]
                if type(a) is not type(b) or a != b:
                    changes.append(name)
        state = ("approved" if approved else "usable" if usable else "unknown" if unknown
                 else "changed" if changes else "veto" if row["veto"] else "review")
        if (p, changes, state) != global_view.get(i) or (p, changes, state) != by_key[key].get(i):
            raise ValueError(f"source pointer or label mismatch at {i}")
        if p is None:
            kind = "first"
        elif unknown:
            kind = "unverified"
        elif (changes == ["migration_at"] and advanced and not switched
              and row["veto"] and previous["veto"] and not items[p]["unknown"]
              and not (usable or approved or items[p]["usable"] or items[p]["approved"])):
            kind = "refresh"
        elif changes or switched:
            kind = "material"
        else:
            kind = "unchanged"
        items.append(dict(i=i, prior=p, market_prior=m, size_switch=switched,
                          prior_change=last_change.get(key), prior_material=last_material.get(key),
                          at=at, migration_at=evidence, age=age, age_s=_text(age_s),
                          elapsed_s=_text(elapsed), cycle_gap=missed, gap=gap, advanced=advanced,
                          state=state, changed=changes, kind=kind, unknown=unknown, usable=usable,
                          approved=approved, topics=_topics(changes, switched, advanced)))
        if changes:
            last_change[key] = i
        if kind == "material":
            last_material[key] = i
        latest[key] = market[pair] = i

    jumps = {k: [] for k in _names}
    for item in items:
        targets = ["all", item["kind"], *item["topics"]]
        if item["prior"] is not None:
            targets.append("repeat")
        targets.extend(k for k in ("unknown", "gap", "usable", "approved", "size_switch") if item[k])
        for k in targets:
            jumps[k].append(item["i"])
    return dict(version=1, source_sha256=sha256(wire).hexdigest(), items=items, jumps=jumps,
                counts={k: len(v) for k, v in jumps.items()})


def validate(model, index):
    """Require exact correspondence to both supplied views and every original ID.

    An external receipt is necessary to detect a wholly replaced or shortened
    but internally consistent source and index.
    """
    _same(index, _reconstruct(model), "index")
