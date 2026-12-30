"""Offline source reader and finite synthetic arithmetic for PIP-234."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parents[4] / "outputs" / "crypto_consensus"
FILES = (
    "data/feeds.py", "data/spot_public.py", "data/spot_teams.py",
    "data/discovery.py", "data/gecko_window.py", "data/review_memory.py",
    "agents/spot_panel.py", "core/voting_engine.py", "docs/spot-markets.md",
)


def insist(condition, what):
    if not condition:
        raise ValueError(what)


def field(src, name):
    tree = ast.parse(src)
    return next(n.value for n in tree.body if isinstance(n, ast.Assign)
                and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)
                and n.targets[0].id == name)


def extract(src):
    symbols = field(src["data/spot_teams.py"], "_SYMBOLS")
    rules = field(src["agents/spot_panel.py"], "_RULES")
    insist(isinstance(symbols, ast.Dict) and isinstance(rules, ast.Dict), "map format")
    classified = set(map(ast.literal_eval, rules.keys))
    counts, seen = {}, set()
    for key, node in zip(symbols.keys, symbols.values, strict=True):
        group = ast.literal_eval(key)
        insist(group not in counts and isinstance(node, ast.Call)
               and isinstance(node.func, ast.Name) and node.func.id == "frozenset"
               and not node.keywords and len(node.args) == 1, "category syntax")
        expr = node.args[0]
        if isinstance(expr, ast.Set):
            items = [ast.literal_eval(n) for n in expr.elts]
        else:
            insist(isinstance(expr, ast.Call) and not expr.args and not expr.keywords
                   and isinstance(expr.func, ast.Attribute) and expr.func.attr == "split",
                   "unexpected symbol list")
            items = ast.literal_eval(expr.func.value).split()
        insist(all(isinstance(x, str) and x.isascii() and x.isalnum()
                   and x == x.upper() for x in items), "label format")
        insist(not seen.intersection(items) and len(set(items)) == len(items), "duplicate label")
        seen.update(items)
        counts[group] = len(items)
    insist(set(counts) == classified | {"stable"} and "stable" not in classified, "category drift")
    insist(set(ast.literal_eval(field(src["data/spot_teams.py"], "TEAM_IDS")))
            == set(counts) | {"other"}, "team IDs drift")
    return {"voting_labels": sum(counts[g] for g in classified),
            "nonvoting_labels": counts["stable"], "mapped_counts": counts,
            "voting_teams": len(classified)}


def cohort(size, cadence, batch, interval, gap):
    """One hundred percent successful same-pool observations. No prices or real clock."""
    insist(size > 0 and size % batch == 0 and cadence >= interval, "invalid clock")
    last = [0] * size
    counts = [0] * size
    n = size // batch
    old = kept = past = first = renewed = reads = 0
    for t in range(cadence, 721, cadence):
        order = sorted(range(size), key=lambda j: (last[j], j))
        due = [j for j in order if t-last[j] >= interval][:batch]
        insist(len(due) == batch, "capacity")
        for j in due:
            age = t - last[j]
            if counts[j]:
                insist(age == cadence * n, "unexpected rotation")
                past += 1
                if age <= gap:
                    renewed += 1
            else:
                first += 1
            if age <= gap:
                kept += 1
            else:
                old += 1
            last[j], counts[j] = t, counts[j]+1
            reads += 1
    theoretical_kept = min(size, batch * (gap // cadence))
    if cadence * n <= gap:
        theoretical_kept = reads
    insist(first == size and past + first == reads == 720 // cadence * batch,
           "discrete accounting")
    insist(kept == theoretical_kept and reads == kept + old, "arithmetic")
    insist(renewed == (past if cadence * n <= gap else 0), "steady clock")
    return {"active": size, "cadence_s": cadence, "steady_gap_s": cadence * n,
            "quotes_after_seed": reads, "second_or_later_revisits": past,
            "second_or_later_preserved": renewed, "preserved_inc_first": kept,
            "reset_inc_first": old}


def check():
    blobs = {f: (PUBLIC / f).read_bytes() for f in FILES}
    data = {f: b.decode("utf-8-sig") for f, b in blobs.items()}
    source = data["data/feeds.py"]
    batch, interval, capacity = [ast.literal_eval(field(source, k))
                                 for k in ("WATCH_BATCH", "WATCH_INTERVAL", "WATCH_CAP")]
    insist((batch, interval, capacity) == (30, 30, 90), "source watch bounds")
    for term in ("waiting.sort(key=lambda m: self._watched[m].checked_at)",
                 "due = waiting[:WATCH_BATCH]", "0 <= c.observed_at - series[-1][0] <= 100",
                 "list[str], limit: int = 3)", "n = max(0, min(limit, 6))",
                 "mints[i:i + 30] for i in range(0, len(mints), 30)",
                 "len(pool) <= n", "delayed[:len(eligible) - 1]"):
        insist(term in source, "watch premise " + term)
    checks = [cohort(n, cadence, batch, interval, 100)
              for n in range(batch, capacity + 1, batch) for cadence in (30, 33, 34, 60, 65)]
    edge = [cohort(batch, t, batch, interval, 100) for t in (100,101)]
    insist(edge[0]["reset_inc_first"] == 0 and edge[1]["preserved_inc_first"] == 0,
           "exact gap check")
    mapped = extract(data)
    return {"source_hashes": {f: sha256(b).hexdigest() for f, b in blobs.items()},
            "method_hashes": {f: sha256((HERE/f).read_bytes()).hexdigest()
                              for f in ("Plan.md", "check.py")},
            "mapped": mapped, "cohorts": checks, "boundary": edge,
            "lower_bounds_for_1000": {"batch_calls": (1000+29)//30,
                                      "default_scans": (1000+2)//3,
                                      "max_scans": (1000+5)//6},
            "calls_made": 0, "orders": 0}


if __name__ == "__main__":
    insist(sys.version_info[:2] == (3,12) and sys.flags.isolated and sys.flags.no_site
           and sys.dont_write_bytecode, "Requires Python 3.12 -B -I -S")
    insist(sys.argv[1:] in (["save"], ["check"]), "save or check")
    result = check()
    b = (json.dumps(result, indent=2, sort_keys=True) + "\n").encode()
    target = HERE / "Review.json"
    if sys.argv[1] == "save":
        with target.open("xb") as f:
            f.write(b)
    insist(target.read_bytes() == b, "evidence changed")
    print(result["mapped"])
    print("cohorts", len(result["cohorts"]), "boundaries", len(result["boundary"]))
    print("review", sha256(b).hexdigest())
