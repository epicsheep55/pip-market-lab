"""PIP-448. Challenge assignment boundaries, not outcomes or private work logs."""
from hashlib import sha256
from pathlib import Path
import re


ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "relay33/Brief.md": "1633801a036ed3da8bf8836dc1b0d7d101400a6551394e409d84d6f2e03e868b",
    "relay128/operator/Reuse.md": "b293160ceb0331f31cfb11145a4e631fea08346bd1072df1bf080f9b704539f0",
    "relay128/ideas/Review.md": "fac9a2a4aaf778a269f5fd5b4cf8664856b219c267526ab1cda791ba258e875c",
}

# Identify the question by a discriminating phrase in the brief. A common
# subject, overlapping source or a different owner's name is insufficient.
BOUNDARY = {
    448: ("single decision sequence", "decision", "review", "existing scores"),
    449: ("October 8, 2025 ZEC", "stop", "named event", "switched records"),
    450: ("modeled total costs vs gross", "booked gap", "gross and costs", "paired feeds"),
    451: ("August 19 to 26 UTC", "exclusion", "fixed week", "switched records"),
    452: ("common with different duration", "booked gap", "purchase groups", "paired feeds"),
    453: ("other feed’s recorded reason", "absence", "unmatched decisions", "recorded reasons"),
    454: ("aligned UTC sale months", "difference", "sale month", "switch and fixed 24h"),
    455: ("restart sales did not repeat exactly", "overlap", "funded sale", "switch restart vs full"),
    456: ("before any purchase decision", "duration disagreement", "nomination", "same ticker and time"),
    457: ("exact shortfall vs cash or daily", "display", "account", "signed balances"),
    458: ("three-way ranking", "rank", "account", "switch, fixed 24h, delayed fixed 24h"),
}


def require(condition, why):
    if not condition:
        raise ValueError(why)


def parse(brief):
    matches = re.findall(r"^\| (\d+) \| (\w+) \| (\w+) \| ([^|]+) \|$", brief, re.M)
    require(len(matches) == len(BOUNDARY), "Missing or added assignment")
    return [(int(i), lead, wording) for i, lead, _, wording in matches]


def registry(rows):
    owners, claims = {}, set()
    for task, owner, text in rows:
        require(task in BOUNDARY and task not in owners, "Duplicate or invalid task")
        require(owner and owner.casefold() not in owners.values(), "Double assignment")
        hits = [n for n, rule in BOUNDARY.items() if rule[0] in text]
        require(hits == [task], "Scope absent, copied or combined")
        question = BOUNDARY[task][1:]
        require(question not in claims, "Two owners claim the same comparison")
        claims.add(question)
        owners[task] = owner.casefold()
    require(owners.keys() == BOUNDARY.keys(), "Incomplete assignment set")
    return owners


def validate(rows, owners):
    # A reporting reference may recur. A primary decision may not be reassigned.
    seen = set()
    for task, owner, scope in rows:
        require(task in owners and owner == owners[task], "Reassigned claim")
        require(scope == BOUNDARY[task][1:] and scope not in seen, "Repeated or substituted metric")
        seen.add(scope)
    require(len(seen) == len(owners), "Missing question")


def combine(parts):
    # Formal partitions of ONE paired closing gap. No observed money is used.
    families = {450: {"gross", "negative costs"},
                452: {"common same hold", "common other hold", "different coin", "one side"}}
    labels = [label for task, label in parts if label in families.get(task, set())]
    require(len(labels) == len(parts) == len(set(labels)), "Duplicate or misowned component")
    require(set(labels) in families.values(), "Mixed or partial decomposition")
    return "one paired closing gap"


def proof():
    docs = []
    for name, expected in SOURCES.items():
        raw = (ROOT / name).read_bytes()
        require(sha256(raw).hexdigest() == expected, "Changed source " + name)
        docs.append(raw.decode("utf-8-sig"))
    brief, reuse, old = docs
    require(all(f"`{key}`" in reuse for key in ("fixed_sales", "hold_changes", "nominations"))
            and "24-hour reference only" in reuse and "seven-day delay" in reuse,
            "Shared baselines changed")
    require("Labels called `delayed` in paired tables mean the new exit policy" in old
            and "Entry timing remained unchanged" in old, "Ambiguous delayed label")
    tasks = parse(brief)
    owners = registry(tasks)
    claims = {n: (n, owner, BOUNDARY[n][1:]) for n, owner in owners.items()}
    validate(claims.values(), owners)
    gross = [(450, x) for x in ("gross", "negative costs")]
    groups = [(452, x) for x in ("common same hold", "common other hold", "different coin", "one side")]
    require(combine(gross) == combine(groups), "Partitions must reconcile to one total")
    rejected = []

    def reject(label, fn, value):
        try:
            fn(value)
        except ValueError:
            rejected.append(label)
        else:
            raise AssertionError("Missed cross-claim " + label)

    reject("duplicate owner alias", registry, [tasks[0], (tasks[1][0], tasks[0][1].upper(), tasks[1][2]), *tasks[2:]])
    reject("hidden second responsibility", registry, [(*tasks[0][:2], tasks[0][2]+tasks[1][2]), *tasks[1:]])
    reject("missing role", registry, tasks[:-1])
    reject("double-count two complete views", combine, gross+groups)
    reject("count the cost twice", combine, gross+[gross[-1]])
    reject("turn a routing count into cash", combine, gross+[(453, "one side")])
    for a,b in ((450,452), (449,453), (454,458), (455,456)):
        for target, source in ((a,b),(b,a)):
            changed = dict(claims)
            changed[target] = (target, owners[target], claims[source][2])
            reject(f"{target} takes {source}", lambda rows: validate(rows, owners), changed.values())
    for n, wrong in ((455, "fixed_sales"), (454, "hold_changes"),
                     (456, "nominations"), (458, "PIP-440 delayed label")):
        changed = dict(claims)
        changed[n] = (n, owners[n], (*claims[n][2][:2], wrong))
        reject(f"{n} takes {wrong}", lambda rows: validate(rows, owners), changed.values())
    return dict(
        decision="Keep eleven questions separate. Count each matched closing gap once.",
        disproof="Costs and purchase groups describe the same gap. Adding both would double it. The older table’s delayed label refers to an exit switch and cannot identify a delayed entry.",
        next_test="For each identical start and fee, compare both partitions with the same signed feed gap. Reject any disagreement and verify the source of the delayed control.",
        checks=len(rejected), cross_claims_rejected=rejected,
        scope="Brief and archived descriptions only. This does not certify delivery or independent samples.",
        fresh_trades=0, live_authority=False)
