"""PIP-412. Index the full validated sequence without sorting or changing any item."""

_KINDS = ("first", "refresh", "material", "unverified", "unchanged")
_FLAGS = ("unknown", "gap", "usable", "approved", "size_switch")
_TOPICS = ("freshness", "approval", "sizing", "route", "safety", "other")
_REQUIRED = frozenset(("i", "prior", "kind", "topics", *_FLAGS))
_KEYS = ("all", "first", "repeat", *_KINDS[1:], *_FLAGS, *_TOPICS)


def jumps(items):
    """Return original zero-based row IDs. Full model and source seals are checked upstream."""
    if type(items) is not list:
        raise ValueError("Expected the complete list of original items")
    index = {name: [] for name in _KEYS}
    for position, item in enumerate(items):
        if type(item) is not dict or not _REQUIRED.issubset(item):
            raise ValueError("Missing jump fields")
        i, prior, kind = item["i"], item["prior"], item["kind"]
        if type(i) is not int or i != position:
            raise ValueError("Repeated, missing or reordered original ID")
        if type(kind) is not str or kind not in _KINDS:
            raise ValueError("Unknown visit kind")
        if prior is not None and (type(prior) is not int or not 0 <= prior < i):
            raise ValueError("Prior review must point to an earlier original ID")
        if (prior is None) != (kind == "first"):
            raise ValueError("First and repeat markers disagree with prior review")
        if any(type(item[key]) is not bool for key in _FLAGS):
            raise ValueError("Expected explicit boolean markers")
        topics = item["topics"]
        if (type(topics) is not list or any(type(t) is not str or t not in _TOPICS for t in topics)
                or len(set(topics)) != len(topics)):
            raise ValueError("Unknown or repeated change topic")
        if kind == "refresh" and any(item[k] for k in ("unknown", "approved", "usable", "size_switch")):
            raise ValueError("A neutral refresh cannot carry a conflicting marker")
        if kind == "unchanged" and item["size_switch"]:
            raise ValueError("A size switch cannot be an unchanged repeat")

        index["all"].append(i)
        index[kind].append(i)
        if prior is not None:
            index["repeat"].append(i)
        for key in _FLAGS:
            if item[key]:
                index[key].append(i)
        for topic in topics:
            index[topic].append(i)
    return index
