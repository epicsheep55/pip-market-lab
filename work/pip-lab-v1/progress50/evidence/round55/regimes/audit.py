"""Link earlier changes on the exact anonymous asset, pool and amount track."""


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def annotate(rows, items):
    """Preserve input order. Only already visited rows can become link targets."""
    _require(type(rows) is list and type(items) is list and len(rows) == len(items),
             "Expected one item per row")
    previous, changes, material = {}, {}, {}
    links = []
    for i, (row, item) in enumerate(zip(rows, items, strict=True)):
        _require(type(row) is dict and type(item) is dict
                 and {"i", "asset", "pool", "principal"} <= row.keys()
                 and {"i", "prior", "kind", "changed"} <= item.keys(),
                 "Missing index or link fields")
        _require(type(row["i"]) is int and type(item["i"]) is int
                 and row["i"] == item["i"] == i, "Rows and items must be in original order")
        key = (row["asset"], row["pool"], row["principal"])
        _require(all(type(x) in (int, str) and (type(x) is int or bool(x.strip()))
                     for x in key), "Invalid track identity")
        prior = item["prior"]
        expected = previous.get(key)
        _require(type(prior) is type(expected) and prior == expected,
                 "Prior must identify the last earlier review of this exact track")
        changed = item["changed"]
        _require(type(changed) is list and all(type(k) is str and k.strip() for k in changed)
                 and len(changed) == len(set(changed)), "Expected distinct changed field names")
        kind = item["kind"]
        _require(type(kind) is str and kind in ("first", "refresh", "material", "unchanged", "unverified")
                 and (kind == "first") == (prior is None), "Inconsistent visit kind")
        # A size switch may be material even without a field change. A neutral
        # timestamp refresh or unverified change can update only the first link.
        links.append(dict(prior_change=changes.get(key), prior_material=material.get(key)))
        previous[key] = i
        if changed:
            changes[key] = i
        if kind == "material":
            material[key] = i
    return links
