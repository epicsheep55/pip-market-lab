"""Read-only review of the paper milestones. Never import or run the installed app."""
import ast
import hashlib
import json
from pathlib import Path
import sys

assert sys.version_info[:2] == (3, 12) and __debug__
base = Path(__file__).resolve().parents[2]
root = base.parents[2]
steps = base / "steps"


def read(path):
    return path.read_text(encoding="utf-8-sig")


def data(path):
    return json.loads(read(path))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source(name):
    return ast.parse(read(root / "outputs/crypto_consensus" / name))


def assignment(tree, name):
    return next(n.value for n in tree.body if isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == name for t in n.targets))


def function(tree, name):
    return ast.unparse(next(n for n in tree.body if getattr(n, "name", "") == name))


strength = source("agents/strength.py")
admission = source("live/admission.py")
voter = source("agents/market.py")
proof = source("agents/proof.py")
routes = source("live/routes.py")
assert "MIGRATION" in ast.literal_eval(assignment(strength, "REQUIRED").args[0])
assert "REQUIRED <=" in function(strength, "qualified")
assert any(ast.unparse(n.test) == "market" and "require(qualified(decision)," in ast.unparse(n)
           for n in ast.walk(admission) if isinstance(n, ast.If))
assert "migration_problem(c, ctx.now)" in function(voter, "migration")
verify = function(proof, "migration_problem")
assert all(t in verify for t in ("c.migration_verified is not True", "c.migration_pool != c.pair",
                                "c.migration_mint != c.mint", "c.dex_id != 'pumpswap'",
                                "not c.migration_source", "fresh(c.migration_at, now, MIGRATION_TTL)"))
assert [ast.literal_eval(assignment(proof, n)) for n in ("MIGRATION_TTL", "QUOTE_TTL")] == [90, 60]
quotes = function(proof, "quote_problem")
assert all(t in quotes for t in ("c.quote_pool != c.pair", "c.quote_mint_in_scope != c.mint",
                                  "fresh(c.quote_at, now, QUOTE_TTL)", "fresh(c.exit_quote_at, now, QUOTE_TTL)",
                                  "0 <= c.exit_quote_at - c.quote_at <= 12"))
programs = set(ast.literal_eval(assignment(routes, "DEX_PROGRAM")))
assert "Pump.fun Amm" in programs and "candidate_pools.add(pool)" in function(routes, "_steps")

# Reuse the independently checked quote evidence without repricing.
prior = base / "evidence/round22/Review.md"
assert digest(prior) == "460be9283fe6059f94ddd125f9e1f835206be2aaaed3ce934818bf36c392cf84"
assert read(prior).count("**Pass.**") == 2 and "0 of 100" in read(prior)
buy, sale = (data(steps / name) for name in ("initial.json", "back.json"))
assert sale["parent"] == digest(steps / "initial.json")
assert buy["minimum"] == sale["input_units"] > 0 and buy["ok"] and sale["ok"]
assert not buy["transaction"] and not sale["transaction"] and set(sale["labels"]) - programs
filtered = data(steps / "Filtered.json")
assert set(filtered["allowed"]) == programs
assert all(filtered[k] is False for k in ("both_screens", "fees_known", "permission"))

plan = read(root / "PLAN.md")
assert all(s in plan for s in ("$8", "$4,000 a month starting with $40,000",
                                "at least 100 completed simulated trades", "10-of-12"))
owners = data(base / "evidence/round6/Dispatch.json")
for row in owners:
    assert row["owner"] in {r["id"] for r in data(base / row["team"] / "Team.json")}
unseen = next(r for r in data(base / "evidence/round3/Queue.json") if r["team"] == "execution")
assert (unseen["done"], unseen["total"]) == (0, 100)
path = data(steps / "Next.json")["steps"]
assert [r["who"].lower() for r in path] == ["execution", "ideas", "costs", "evidence", "robustness", "you"]
assert {r["who"].lower() for r in path[:-1]} == {r["team"] for r in owners}
assert [(r.get("gone"), r.get("n")) for r in path] == [(1, 4), (0, 1), (0, 1), (0, 100), (0, 4), (None, None)]
assert [t[0] for t in path[0]["todo"]] == ["done", "wait", "wait", "wait"]
assert not any(t[0] == "done" for stage in path[1:] for t in stage["todo"])
market = path[0]["todo"]
assert "This strategy requires a verified PumpSwap market" in market[0][2]
assert "90 seconds" in market[1][2] and "12 seconds" in market[2][2] and "62¢" in market[3][2]
assert "paper test only" in path[0]["next"] and "No wallet action" in path[-1]["next"]
memo = read(steps / "Eligibility.md")
assert all(s in memo for s in ("One of four", "Two of four", "100 fresh trades", "Only Evidence",
                                "90 seconds", "60 seconds", "12 seconds", "cannot predict the price"))
for name in ("Next.json", "Eligibility.md"):
    print(name, digest(steps / name))
print("Market requirements 1/4 | Quote rehearsal 2/4 | Documented fresh trades 0/100")
