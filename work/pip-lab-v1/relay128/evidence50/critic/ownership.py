"""Static review of 128 declared files. Never follow references or run team code."""
import ast
import csv
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import io
import json
from pathlib import Path
import re
from unicodedata import normalize

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[1]
TEAMS = "challenge costs dataset evidence50 execution ideas opportunity robustness routing validation visual".split()
LAUNCH = "c7388fece7dfe3972e709ed64ec3b2b484f9071fc59236ca81725164bbb157a8"
MANIFESTS = "0651144ef7ff0ecd649f77cf5deb0934221177b60b09f138950b338edc8cdd2f"
ARTIFACTS = "93a7aee692ae84a4ae980a21a39d0df2edba738c387fe804b4572654c0189f33"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def pin(data):
    return sha256(data).hexdigest()


def combined(raw):
    pairs = {name: pin(content) for name, content in raw.items()}
    return pin(json.dumps(pairs, sort_keys=True, separators=(",", ":")).encode())


def norm(text):
    return " ".join(normalize("NFKC", text).casefold().split())


def collect():
    launch = (HERE / "Launch.json").read_bytes()
    require(pin(launch) == LAUNCH, "Role receipt changed")
    names = json.loads(launch)["result"]
    raw = {team: (BASE / team / "Owners.json").read_bytes() for team in TEAMS}
    require(combined(raw) == MANIFESTS, "Owner lists changed since inspection")
    names_seen, by_name, labels, paths, kinds = [], {}, set(), set(), Counter()
    for team, source in raw.items():
        root = BASE / team
        for entry in json.loads(source):
            who, path = entry["id"], entry["file"]
            target = root / path
            role = team + "/" + who
            names_seen.append("/root/" + (team if team == who else role))
            require(role not in by_name and (team == who or path.startswith(who + "/")), role)
            require(target.resolve() == target and target.is_relative_to(root) and target.is_file(), role)
            require(norm(str(target)) not in paths and norm(entry["task"]) not in labels, role)
            paths.add(norm(str(target)))
            labels.add(norm(entry["task"]))
            by_name[role] = target.read_bytes()
            kinds[target.suffix] += 1
    require(pin(("\n".join(sorted(names_seen))+"\n").encode()) == names["roster_paths_sha256"],
            "Role coverage differs from launch")
    require(combined(by_name) == ARTIFACTS, "At least one designated artifact changed")
    require(len(by_name) == len(set(by_name.values())) == names["matched_roles"] == 128, "Duplicate file")
    text = {name: data.decode("utf-8-sig") for name, data in by_name.items()}
    require(len(set(map(norm, text.values()))) == 128 and all(norm(x) for x in text.values()),
            "Blank or typography-only equivalent")
    # Check the declared artifact itself. Linked receipts and code stay out of scope.
    functions = {}
    for team, source in raw.items():
        for entry in json.loads(source):
            suffix = Path(entry["file"]).suffix
            key = team + "/" + entry["id"]
            content = text[key]
            if suffix == ".py":
                for node in ast.walk(ast.parse(content)):
                    if isinstance(node, ast.FunctionDef) and len(list(ast.walk(node))) > 40:
                        owners = functions.setdefault(ast.dump(node), set())
                        owners.add(key)
            elif suffix == ".json":
                require(json.loads(content), key)
            elif suffix == ".csv":
                table = csv.reader(io.StringIO(content))
                n = len(next(table))
                require(n and all(len(row) == n for row in table), key)
    return text, dict(roles=len(names_seen), files=len(paths), task_labels=len(labels),
                      formats=dict(kinds), identical_large_functions=sum(len(v)>1 for v in functions.values()))


def intersections(text):
    sample = json.loads(text["opportunity/sample"])
    repeated = {(row["hours"], row["feed"], fee): (row["full"], row["restart"], row["repeated"])
                for row in sample["counts"] for fee in sample["each_row_applies_separately_to_micro"]}
    shown = {(row["hours"], row["feed"], row["micro"]):
             (row["full_sales"], row["sales"], row["repeated"])
             for row in json.loads(text["visual/restarts"])["rows"]}
    require(len(shown) == 12 and repeated == shown, "Restart counts diverged")
    totals = []
    for duration in (24, 48, 72):
        full, short, reused = [sum(items) for items in zip(*(v for k, v in shown.items() if k[0] == duration))]
        require(short == reused and re.search(
            rf"\| \[{duration} hours\].*?\| {full} \| {short} \| 0 \|", text["validation/selection"]),
            "Selection narrative disagrees")
        totals.append(reused)
    def cases(name):
        return {(row["window"], row["feed"], row["micro"]): row
                for row in csv.DictReader(io.StringIO(text[name])) if row.get("fixed_hours", "24") == "24"}
    lead, attribution = cases("ideas/ideas"), cases("ideas/residual")
    require(len(lead) == 8 and lead.keys() == attribution.keys(), "Unmatched reference")
    shared = {"shared":"shared", "lost":"lost", "added":"added", "shared_net_change":"shared_delta",
              "lost_net_effect":"lost_delta", "added_net_effect":"added_delta", "delta":"total_delta"}
    identical = sum(Fraction(lead[case][k]) == Fraction(attribution[case][v])
                    for case in lead for k,v in shared.items())
    require(identical == 56, "Decomposition mismatch")
    lookup = text["challenge/lookup"].replace(",", "")
    pairs = [(69,1205), (50,1215), (12,282), (9,280), (491,773), (106,180)]
    for i, (n,d) in enumerate(pairs):
        secondary = text["challenge/overlap" if i<4 else "challenge/independence"].replace(",", "")
        require(f"{n}/{d}" in lookup and (f"{n} / {d}" if i<4 else f"| {n} | {d} |") in secondary,
                "Repeated schedule comparison changed")
    return dict(restart_counts_by_duration=totals, repeated_comparison_values=identical,
                repeated_schedule_fractions=len(pairs))


def proof():
    texts, summary = collect()
    return dict(summary, **intersections(texts))


if __name__ == "__main__":
    print(json.dumps(proof(), sort_keys=True))
