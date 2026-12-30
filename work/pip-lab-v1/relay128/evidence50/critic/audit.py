"""PIP-436 independent rejection tests. No report can create evidence."""
from copy import deepcopy
from hashlib import sha256
from json import loads
from pathlib import Path
from unicodedata import normalize


SOURCES = {
    "evidence/round25/Status.json": "c5fda3f63006c3bef5987ad59b45293fa4b922c416024206e254e79f1b5ba178",
    "ops/Seventeenth.json": "c41ac41c2f08b8d191d466dea9249dff52dc6a86af87f220414147b01ecfc77a",
    "ops/Seventeenth.md": "cc632020e22d5f3ea8944052bc80b613de329753e6f2178e3aedefff349f5e0d",
}
BASE = Path(__file__).resolve().parents[3] / "progress50"
OWNERS = "Execution Ideas Costs Evidence Robustness You".split()
TEAMS = "evidence50 execution costs robustness ideas routing opportunity validation dataset visual challenge".split()
SCORE = [[1, 4], [0, 1], [0, 1], [0, 100], [0, 4], None]
MARKS = [10, 25, 50, 100]


def require(ok, message):
    if not ok:
        raise ValueError(message)


def exact(value, expected):
    if type(value) is not type(expected):
        return False
    if type(expected) is list:
        return len(value) == len(expected) and all(exact(x, y) for x, y in zip(value, expected))
    if type(expected) is dict:
        return value.keys() == expected.keys() and all(exact(value[k], v) for k, v in expected.items())
    return value == expected


def fixed(obj, **items):
    require(type(obj) is dict and all(k in obj and exact(obj[k], v) for k, v in items.items()),
            "Unexpected value, missing field or misleading type")


def phrase(text):
    require(type(text) is str and text.strip() and text.isprintable(), "Missing explanation")
    return " ".join(normalize("NFKC", text).casefold().split())


def source(name):
    data = (BASE / name).read_bytes()
    require(sha256(data).hexdigest() == SOURCES[name], "Unsealed status input")
    return loads(data) if name.endswith(".json") else data.decode("utf-8")


def history(pair):
    prior, report = pair
    fixed(prior, synthetic=False, verified_trades=0, live_authority=False,
          owner_decision="Reserved for the owner", evidence="Market requirement only")
    require(len(prior["steps"]) == 6, "Missing or appended step")
    for i, row in enumerate(prior["steps"]):
        score = SCORE[i] or [None, None]
        fixed(row, step=i+1, who=OWNERS[i], gone=score[0], n=score[1],
              state="waiting" if i else "current")
    fixed(prior["record"], completed=0, missed=0, open=0,
          marks=[dict(mark=n, reached=False, reviewed=False, digest=None) for n in MARKS])
    fixed(prior["sample"], confirmed=False, qualifying=0, route_verified=False, costs_verified=False)
    fixed(report, contributors=50, verified_trades=0, live_authority=False, strategy_accepted=False,
          step_credit=0, all_full_pass=0, repeated_three_day_sales=60,
          simulated_sales={"24": 678, "48": 526, "72": 420})
    fixed(report["distinct"], choice=120, path=121, flow=358)
    require(len(report["inputs"]) == 127 and set(report["roles"]) == set(TEAMS[:5]),
            "Inputs and contributors are different populations")
    identities = set()
    for team, people in report["roles"].items():
        require(len(people) == 9 and "critic" in people, "Historical assignment incomplete")
        identities.update((team, phrase(person)) for person in [team, *people])
    require(len(identities) == report["contributors"], "Duplicated team member")


def reject(check, original, edits):
    tested = 0
    for label, path, replacement in edits:
        altered = deepcopy(original)
        target = altered
        for part in path[:-1]:
            target = target[part]
        target[path[-1]] = deepcopy(replacement)
        try:
            check(altered)
        except ValueError:
            tested += 1
        else:
            raise AssertionError("Accepted invalid example: " + label)
    return tested


def proof():
    prior = source("evidence/round25/Status.json")
    report = source("ops/Seventeenth.json")
    narrative = source("ops/Seventeenth.md")
    require("false count of 105" in narrative and "zero verified forward trades" in narrative,
            "The historical warning is absent")
    history([prior, report])
    edits = [
        ("prior sample", (0, "sample", "confirmed"), True),
        ("fiction", (0, "synthetic"), True),
        ("automatic market", (0, "steps", 0, "gone"), 2),
        ("accepted strategy", (1, "strategy_accepted"), True),
        ("claimed checkpoint", (0, "record", "marks", 0, "reached"), True),
        ("owner bypass", (0, "owner_decision"), "automatic"),
        ("historical paper count", (0, "record", "completed"), 105),
        ("double count", (1, "repeated_three_day_sales"), 0),
        ("simulations passed", (1, "all_full_pass"), 12),
        ("distinct choice inflation", (1, "distinct", "choice"), 420),
        ("independent roles", (1, "contributors"), 127),
        ("new staffing counted retroactively", (1, "contributors"), 128),
        ("duplicate role under case alias", (1, "roles", "evidence50", 0), " CRITIC "),
        ("historical progress credit", (1, "step_credit"), 1),
        ("false authority", (1, "live_authority"), True),
    ]
    for count in (False, 50, 60, 105, 120, 127, 128, 420, 840):
        edits.append(("historic total", (1, "verified_trades"), count))
    n = reject(history, [prior, report], edits)
    return dict(decision="Hold at 1/4. Keep the owner decision separate.",
                disproof="Every three-day restart sale repeats. Counting them twice would give 105 per case. Neither team assignments nor historical rows establish a new close.",
                next_test="Independently verify one fresh candidate and its pool before awarding the second market requirement.",
                checks=n, claims=dict(historical_contributors=50, source_files=127,
                                     repeated_sales=60, distinct_choices=120, verified_trades=0,
                                     automatic_credit=False, live_authority=False))


def validate(result):
    fixed(result, task="PIP-436", score=SCORE, verified_trades=0, automatic_credit=False,
          live_authority=False, checkpoints=MARKS,
          publication=dict(id=447, owner="Operator", requires=list(range(436, 447))))
    allowed = set("task score verified_trades automatic_credit live_authority steps next_action "
                  "scopes publication checkpoints evidence boundaries dedupe checks".split())
    require(set(result) <= allowed, "Unexpected parallel priority, authorization or roster")
    steps = result.get("steps")
    require(type(steps) is list and len(steps) == 6, "Unexpected step count")
    actions = set()
    for i, step in enumerate(steps):
        fixed(step, step=i+1, owner=OWNERS[i], requires=[i] if i else [],
              state=("blocked" if i == 0 else "owner_only" if i == 5 else "waiting"))
        require(set(step) <= set("step owner requires state action blocker accept stop unit title".split())
                and type(step.get("action")) is str, "Parallel step or invalid action")
        for k in ("action", "blocker", "accept", "stop"):
            phrase(step.get(k))
        actions.add(phrase(step["action"]))
    require(len(actions) == 6 and result.get("next_action") == steps[0]["action"],
            "Priority not uniquely anchored to step one")
    scopes = result.get("scopes")
    require(type(scopes) is list and len(scopes) == len(TEAMS), "Unexpected task count")
    graph, outputs = {}, set()
    for scope in scopes:
        require(type(scope) is dict and set(scope) == set("id owner requires role deliverable stop".split()),
                "Hidden responsibility or independent credit")
        ident = scope["id"]
        require(type(ident) is int and 436 <= ident <= 446 and ident not in graph
                and scope["owner"] == TEAMS[ident-436], "Duplicate or reassigned scope")
        for k in ("role", "deliverable", "stop"):
            phrase(scope[k])
        outputs.add(phrase(scope["deliverable"]))
        deps = scope["requires"]
        require(type(deps) is list and all(type(k) is int and 436 <= k <= 446 for k in deps)
                and len(set(deps)) == len(deps), "Duplicate, unknown or publication dependency")
        graph[ident] = set(deps)
    require(len(outputs) == len(TEAMS), "Duplicate deliverable under different ownership")
    reached = set()
    while len(reached) < len(graph):
        ready = {node for node, needs in graph.items() if needs <= reached} - reached
        require(ready, "Mandatory audit dependency cycle")
        reached.update(ready)


def challenge(result):
    validate(result)
    a, b = result["scopes"][:2]
    edits = [
        ("second priority", ("next_action",), result["steps"][1]["action"]),
        ("duplicate priority", ("next_actions",), [result["next_action"]]),
        ("sixth step credit", ("score", 5), [1, 1]),
        ("simulated progress", ("score", 3, 0), 105),
        ("integer alias", ("score", 0, 0), True),
        ("checkpoint erasure", ("checkpoints",), [10, 50, 100]),
        ("automatic credit", ("automatic_credit",), True),
        ("permission", ("live_authority",), True),
        ("role count promotion", ("verified_trades",), 128),
        ("duplicate owner", ("scopes", 1, "owner"), a["owner"]),
        ("duplicate ID", ("scopes", 1, "id"), a["id"]),
        ("duplicate output", ("scopes", 1, "deliverable"), a["deliverable"]),
        ("extra assignment", ("scopes",), result["scopes"] + [dict(b, id=448)]),
        ("embedded scope", ("scopes", 0, "subtasks"), [448]),
        ("independent pass", ("scopes", 0, "automatic_credit"), True),
        ("scope cycle", ("scopes", 0, "requires"), [a["id"]]),
        ("publication cycle", ("scopes", 0, "requires"), [447]),
        ("early publication", ("publication", "requires"), list(range(436, 446))),
        ("scope publishes itself", ("publication", "owner"), a["owner"]),
        ("second current step", ("steps", 1, "state"), "blocked"),
        ("step loop", ("steps", 0, "requires"), [6]),
        ("owner bypass", ("steps", 5, "owner"), "Operator"),
        ("empty stop", ("steps", 0, "stop"), " "),
    ]
    for i in range(1, 6):
        edits.append(("waived prerequisite", ("steps", i, "requires"), []))
    cycle = deepcopy(result["scopes"])
    cycle[0]["requires"], cycle[1]["requires"] = [b["id"]], [a["id"]]
    edits.append(("two-team loop", ("scopes",), cycle))
    n = reject(validate, result, edits)
    return dict(decision="Hold. The report cannot award credit.", checks=n,
                rejected=n, visible_priorities=1, mandatory_cycles=0, scopes=len(TEAMS))
