"""Invented examples only. Run in Python 3.12 with -I -B -S."""
from collections import Counter
from hashlib import sha256
from itertools import accumulate, product
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from verify import count

LABELS = ("old", "sol", "unresolved", "ambiguous", "absent")
SPECIFIC = {"old", "sol"}
PLAN = HERE.parents[1] / "approval_groups" / "Plan.md"
PIN = "769a0d5b3b7749053b8fe6beb331791ad1e6a42e87f3bef8b231cede13928c8d"


def spans(ts):
    """Find *every* contiguous partition satisfying the frozen rule, in ms."""
    valid = []
    for mask in range(1 << (len(ts) - 1)):
        cuts = [0] + [j for j in range(1, len(ts)) if mask & (1 << (j - 1))] + [len(ts)]
        parts = list(zip(cuts, cuts[1:]))
        if all(ts[j-1] - ts[i] <= 120000 and
               (j == len(ts) or ts[j] - ts[i] > 120000) for i, j in parts):
            valid.append(parts)
    assert len(valid) == 1
    return valid[0]


def trial(samples):
    expected = {a: dict.fromkeys(LABELS, 0) for a in LABELS}
    outcomes = Counter()
    sizes, pools = [], []
    for ts, labels in samples:
        assert len(ts) == len(labels)
        pools.append([((1800000000000+t)/1000, i+1, labels[i])
                      for i, t in reversed(list(enumerate(ts)))])
        for i, j in spans(ts):
            sizes.append(j-i)
            a = labels[i]
            for b in labels[i+1:j]:
                expected[a][b] += 1
                code = "unknown" if {a,b} - SPECIFIC else "same" if a == b else "changed"
                outcomes[code] += 1
    result = count(pools)
    assert result == dict(
        approvals=sum(sizes), pools=len(samples), groups=len(sizes),
        multi=sum(x > 1 for x in sizes), max_group=max(sizes, default=0),
        additional=sum(sizes) - len(sizes), same=outcomes["same"],
        changed=outcomes["changed"], unknown=outcomes["unknown"], matrix=expected)
    return result


def main():
    assert __debug__ and sys.version_info[:2] == (3, 12)
    assert sha256(PLAN.read_bytes()).hexdigest() == PIN
    assert trial([])["additional"] == 0
    n = 0
    for length in range(1, 7):
        for steps in product((1, 60000, 119999, 120000, 120001), repeat=length-1):
            ts = list(accumulate(steps, initial=0))
            trial([(ts, (LABELS * 2)[:length])])
            n += 1
    for labels in product(LABELS, repeat=3):
        trial([([0, 60000, 120000], labels)])
    a = ([0, 1000], ["old", "old"])
    b = ([0, 1000], ["sol", "sol"])
    c = ([0, 1000], ["old", "sol"])
    d = ([0, 1000], ["sol", "old"])
    same, changed = trial([a,b]), trial([c,d])
    assert same["same"] == changed["changed"] == 2
    # Same approvals, first-label counts and repeat-label counts in each world.
    assert all(Counter(x[1][i] for x in [a,b]) == Counter(x[1][i] for x in [c,d])
               for i in range(2))
    mixed = trial([([0, 120000, 120001, 240001], ["old","sol","absent","absent"]), a])
    assert mixed["groups"] == 3 and mixed["same"] == mixed["changed"] == mixed["unknown"] == 1
    assert count([[(119, 1, "old")]])["groups"] + count([[(120, 2, "old")]])["groups"] == 2
    good = [(1, 1, "old")]
    invalid = [[]] + [good + [row] for row in (
        (1,2,"sol"), (2,1,"old"), (122,1,"old"), (122,0,"sol"), (2,2,"other"),
        (True,2,"old"), (2,True,"sol"), (float("nan"),2,"sol"), (float("inf"),2,"old"))]
    for pool in invalid:
        try:
            count([good,pool])
        except ValueError:
            continue
        raise AssertionError("invalid block accepted")
    proof = dict(kind="synthetic only", plan=PIN, python="3.12",
                 files={f:sha256((HERE/f).read_bytes()).hexdigest() for f in ("verify.py","controls.py")},
                 timing_sequences=n, three_label_sequences=5**3, refused_blocks=len(invalid),
                 empty_block=True, separate_blocks=True, mixed_pools=mixed,
                 identical_margins=dict(world_A_same=same["same"], world_B_changed=changed["changed"]))
    raw = (json.dumps(proof, sort_keys=True, indent=2) + "\n").encode()
    result = HERE / "Controls.json"
    if sys.argv[1:] == ["--save"]:
        with result.open("xb") as f:
            f.write(raw)
    assert result.read_bytes() == raw
    print("Verified synthetic controls", sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
