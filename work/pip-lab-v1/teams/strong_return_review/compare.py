"""PIP-103 independent interval selection and follow-up counts. Pure, in-memory only."""
from bisect import bisect_left, bisect_right
from collections import defaultdict

FIELDS = ("starts pools wait wait3 returning first strict any history other veto pattern "
          "approval any_approval other_approval").split()


def _clock(indexes, times):
    """Take the leftmost remaining review, then discard its half-open exclusion interval."""
    stamps = [times[i] for i in indexes]
    pos = 0
    while pos < len(indexes):
        yield indexes[pos]
        pos = bisect_left(stamps, stamps[pos] + 1200, pos + 1)


def _counts(seq, times, i):
    a = seq[i]
    lo = bisect_right(times, a["at"])
    hi = bisect_right(times, a["at"] + 1200)
    later = [r for r in seq[lo:hi] if r["cycle"] > a["cycle"]]
    approved = any(r["approved"] for r in later)
    firsts = [r for r in later if 300 <= r["observed"] - a["observed"] <= 600]
    # Enumerate paths in decision order. The first feasible path may start too late
    # to count as strict, in which case none of its terminal votes are credited.
    path = next(((j, z) for j, y in enumerate(firsts) for z in later
                 if z["at"] > y["at"] and z["cycle"] > y["cycle"]
                 and 300 <= z["observed"] - y["observed"] <= 600), None)
    terminal = path[1] if path is not None and path[0] == 0 else None
    data = dict(starts=1, wait=a["waits"] > 0, wait3=a["waits"] == 3,
                returning=bool(later), first=bool(firsts), strict=terminal is not None,
                any=path is not None, any_approval=approved,
                other_approval=approved and not (terminal and terminal["approved"]))
    if terminal is not None:
        data.update(history=terminal["history"], other=terminal["strong"], veto=terminal["veto"],
                    pattern=terminal["pattern"], approval=terminal["approved"])
    return data


def compare(rows, start, end):
    """Compare eligible public-style rows in [start, end). No inputs are mutated or retained."""
    pools = defaultdict(list)
    for row in rows:
        if start <= row["at"] < end:
            pools[row["pool"]].append(row)
    out = dict(eligible=sum(map(len, pools.values())), potential=0, shared=0, displaced=0)
    for label in ("original", "strong", "added"):
        out[label] = dict.fromkeys(FIELDS, 0)
    for items in pools.values():
        seq = sorted(items, key=lambda r: (r["at"], r["cycle"]))
        times = [r["at"] for r in seq]
        choices = range(bisect_left(times, end - 1200))
        candidates = [i for i in choices if seq[i]["strong"] and not seq[i]["approved"]]
        original = set(_clock(choices, times)).intersection(candidates)
        strong = set(_clock(candidates, times))
        out["potential"] += len(candidates)
        out["shared"] += len(original & strong)
        out["displaced"] += len(original - strong)
        outcomes = {i: _counts(seq, times, i) for i in original | strong}
        for label, selected in (("original", original), ("strong", strong), ("added", strong - original)):
            out[label]["pools"] += int(bool(selected))
            for i in selected:
                for key, flag in outcomes[i].items():
                    out[label][key] += int(flag)
    return out
