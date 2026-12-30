"""Reconcile PIP-119 releases using public aggregates only. Never load the scanner."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import time

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
STUDY = LAB / "approval_groups"
PIN = "7a668940603606af71e28292d4c633bca419329a1be9eb66a5888ded7c3ebc87"
LABELS = {"old", "sol", "absent", "unresolved", "ambiguous"}
KEYS = "approvals pools groups multi max_group additional same changed unknown".split()


def digest(path):
    assert path == path.resolve() and path.is_relative_to(LAB)
    return sha256(path.read_bytes()).hexdigest()


def read(path, pin):
    assert digest(path) == pin
    data = json.loads(path.read_bytes())
    assert digest(path) == pin
    return data


def counts(row, keys):
    assert set(row) == set(keys)
    assert all(type(v) is int and v >= 0 for v in row.values())


def reconcile(x, notices):
    assert set(x) == set(KEYS) | {"matrix"}
    counts({k:x[k] for k in KEYS}, KEYS)
    m = x["matrix"]
    assert set(m) == LABELS and set(notices) == {"all","first","repeat"}
    for row in [*m.values(), *notices.values()]:
        counts(row, LABELS)
    n, p, g, u, k, r, same, change, unknown = [x[key] for key in KEYS]
    assert n == sum(notices["all"].values()) == g+r
    assert p == sum(notices["first"].values()) <= g
    assert bool(n) == bool(p) == bool(g) == bool(k)
    assert u <= min(g,r) and bool(u) == bool(r)
    if r:
        assert k-1+u-1 <= r <= (k-1)*u
    else:
        assert k == int(bool(n))
    assert r == sum(sum(row.values()) for row in m.values()) == same+change+unknown
    assert same == m["old"]["old"] + m["sol"]["sol"]
    assert change == m["sol"]["old"] + m["old"]["sol"]
    later = {}
    minimum = maximum = 0
    for label in LABELS:
        assert notices["first"][label] + notices["repeat"][label] == notices["all"][label]
        later[label] = notices["repeat"][label] - sum(row[label] for row in m.values())
        assert later[label] >= 0
        starts = notices["first"][label] + later[label]
        additions = sum(m[label].values())
        assert additions <= starts * max(k-1, 0)
        if additions:
            minimum += (additions + k - 2)//(k-1)
            maximum += min(starts, additions)
    assert sum(later.values()) == g-p and minimum <= u <= maximum
    return later


def block(i, links):
    assert 0 <= i <= 6
    start = 1798417800 + 10800*i
    end = start+10800
    assert time.time() >= end+3630
    proof = digest(STUDY / f"Groups-{i}.json")
    group = read(STUDY / f"Groups-{i}.json", proof)
    assert group["pin"] == PIN and group["i"] == i
    h, j = group["block"], group["notice"]
    path = read(LAB / "approval_path" / f"Block-{i}.json", h)
    notice = read(LAB / "notice" / f"Period-{i}.json", j)
    assert path["pin"] == links["approval_path/Design.json"]
    assert notice["method"] == links["notice/Design.json"] and notice["public"] == h
    assert path["index"] == notice["i"] == i
    assert path["start"] == notice["from_utc"] == start
    assert path["end"] == notice["until_utc"] == end and path["through"] == end+3600
    x = group["values"]
    assert all(x[key] == path["result"][key] for key in ("approvals", "pools"))
    later = reconcile(x, notice["counts"])
    return dict(i=i, references="/".join((proof,h,j)), later_group_starts=later,
                totals={key:x[key] for key in KEYS})


def main():
    assert __debug__ and sys.version_info[:2] == (3,12)
    code = read(STUDY / "Code.json", PIN)
    plan = read(STUDY / "Design.json", code["spec"]["plan"])
    assert plan["at"] <= code["at"] < 1798461000
    assert digest(STUDY/"compare.py") == code["spec"]["code"]
    assert digest(HERE/"verify.py") == code["spec"]["independent"]
    for file in ("approval_groups/Plan.md","approval_path/Design.json","notice/Design.json"):
        assert digest(LAB/file) == plan["inputs"][file]
    ids = [int(i) for i in sys.argv[1:] if i != "--save"]
    assert ids and ids == sorted(set(ids)) and (max(ids)<4 or min(ids)>=4)
    result = dict(scope="released aggregate links and arithmetic only",
                  checker=digest(HERE/"release.py"), code=PIN,
                  blocks=[block(i, plan["inputs"]) for i in ids])
    raw = (json.dumps(result, sort_keys=True, indent=2)+"\n").encode()
    path = HERE / ("Checked-" + "-".join(map(str,ids)) + ".json")
    if "--save" in sys.argv and not path.exists():
        with path.open("xb") as f:
            f.write(raw)
    if path.exists():
        assert path.read_bytes() == raw
    print("Reviewed blocks", ids, sha256(raw).hexdigest())


if __name__ == "__main__":
    main()
