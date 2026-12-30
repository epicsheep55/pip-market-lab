"""PIP-363. Read snapshots as text only. No staged module is imported or run."""
import ast
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3] / "steps/screen"
OLD, NEW = [ROOT / name for name in ("before", "revision")]
ENTRY = "test_entry_quotes.py"
ADDED = "test_order_consistency.py"
for path, expected in {
    OLD / "tests" / ENTRY: "82f5fd4cd923f68ffbc5cf4470160d969f0c10e4d4c651d6a9a66b7bb979b4a6",
    NEW / "tests" / ENTRY: "58b048c9a8616b63652cd5015ed39b4c695f1f36a1175aa71e55abc15ca19e31",
    NEW / "tests" / ADDED: "b930cf89e2f12f421362f3400116c085e1ae242a06091a5e76cd8661a3e5b22b",
    NEW / "tests/test_bridge_hint.py": "cc33db15b99cae6aaf0c8f0c968a0fc760b7baa6e8a43a156ffbae1818e00492",
    NEW / "tests/test_public_routing.py": "232a027ebe0e897babef6a2e42b0d427973972dbdb3f9ec5ef7902ac5d3c0b33",
    NEW / "data/entry_quotes.py": "f1bdb81862225efe89a50f3e8d7acf801eb47e5602f3ec109d6ef34c729b6035",
    OLD / "data/entry_quotes.py": "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c",
}.items():
    assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, path


def suite(root):
    tests = root / "tests"
    return {p.relative_to(tests).as_posix(): p.read_bytes() for p in tests.rglob("*.py")}


def methods(tree):
    return {n.name: n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


old, new = suite(OLD), suite(NEW)
assert new.keys() - old.keys() == {ADDED} and not old.keys() - new.keys()
assert {name for name in old if old[name] != new[name]} == {ENTRY}
assert {name for name in new if b"_single_bridge" in new[name]} == {
    ENTRY, "test_bridge_hint.py", "test_public_routing.py", ADDED}
original, revised = ast.parse(old[ENTRY]), ast.parse(new[ENTRY])
helper = methods(revised)["_single_bridge"]
mapping = helper.body.pop(1)
expected = """bridge = {"Raydium CLMM": BRIDGE_B,
    "Raydium CP": str(Pubkey.from_bytes(bytes([8]) * 32))}.get(venue, BRIDGE_A)"""
assert ast.dump(mapping) == ast.dump(ast.parse(expected).body[0])
steps = [n for n in ast.walk(helper) if isinstance(n, ast.Call) and ast.unparse(n.func) == "_step"]
assert len(steps) == 2
for step in steps:
    assert ast.unparse(step.args[4]) == "bridge"
    step.args[4] = ast.Name(id="BRIDGE_A", ctx=ast.Load())
assert ast.dump(original) == ast.dump(revised)
print("Prior Python test files", len(old), "byte-identical", len(old) - 1,
      "helper-only", 1, "new", len(new) - len(old))
prior_tests = sum(name.startswith("test_") for name in methods(original))
prior_asserts = sum(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                    and n.func.attr.startswith("assert") for n in ast.walk(original))
print("Entry test methods", prior_tests, "assertion sites preserved", prior_asserts)

fresh = methods(ast.parse(new[ADDED]))


def require(method, *snippets):
    text = ast.unparse(method)
    for s in snippets:
        assert s in text, (method.name, s)


entry = methods(original)
require(entry["test_pump_bridge_replaced_by_fresh_cp_quote_on_either_leg"],
        "for retry_buy in (True, False)", "self.assertEqual(result.impact_pct, 0.54)",
        "self.assertEqual((result.quote_pool, result.return_quote_raw), (POOL, MIN_BACK))")
require(entry["test_three_hop_entry_never_counts_but_can_prompt_a_two_hop_quote"],
        "'Raydium CP' if len(self.requests) == 2 else 'Raydium'",
        "self.assertTrue(result.quote_full, result.quote_status)", "self.assertEqual(len(self.requests), 3)")
require(entry["test_alternate_quote_never_bypasses_impact_or_after_fee_limits"],
        "('Raydium', 'Pump.fun Amm', 'Raydium CP')[n - 1]",
        "self.assertIn('Impact' if excessive_impact else '5%', route_risk(result, plan, time.time()))")
hint = methods(ast.parse(new["test_bridge_hint.py"]))
require(hint["test_narrow_buy_and_separate_return_filters_bind_real_minimum"],
        "'Raydium' if n == 1 else 'Raydium CLMM'", "self.assertTrue(result.quote_full, result.quote_status)")
require(hint["test_v4_mixed_detour_keeps_cp_hint"], "_single_bridge(data, 'Raydium CP')",
        "self.assertTrue(result.quote_full)")
require(hint["test_narrow_rejected_first_request_never_reuses_the_same_filter"],
        "self.assertFalse(result.quote_full)", "self.assertIsNone(result.return_quote_raw)")
require(entry["test_alternate_still_requires_audited_pool_and_valid_return"],
        "['ammKey'] = BRIDGE_B", "self.assert_unusable(result)",
        "self.assertIn('route misses audited pool', result.quote_status)")


require(fresh["blocked"], "self.assertIn(reason, result.quote_status)",
        "self.assertEqual(len(self.requests), count)", "self.assertFalse(result.quote_full)",
        "self.assertIsNone(getattr(result, name))", "result.quote_pool, result.quote_mint_in_scope")
require(fresh["test_two_different_venue_names_on_one_key"], "('Raydium CP', 'Raydium CLMM')",
        "_single_bridge(d, 'Raydium' if i == 1 else bad)",
        "[0 if i == 1 else -1]['swapInfo']['ammKey'] = BRIDGE_A",
        "self.blocked(await self.run_pair(change), 'conflicting route labels', 2)")
require(fresh["test_alias_cannot_hide_in_the_replacement_leg"],
        "('Pump.fun Amm', 'Raydium CP', 'Raydium')[i - 1]",
        "[0 if i < 3 else -1]['swapInfo']['ammKey'] = BRIDGE_A",
        "self.blocked(await self.run_pair(change), 'conflicting route labels', 3)")
require(fresh["test_legitimate_fresh_bridge_and_no_shared_state"],
        "('Raydium', 'Raydium CP', 'Raydium CLMM')", "self.assertTrue((await self.run_pair(change)).quote_full)")
require(fresh["test_no_label_mutation_on_failure"], "self.assertEqual(pair, {BRIDGE_A: 'Raydium'})")
print("New tests", sum(name.startswith("test_") for name in fresh), "direct alias cases 2, retry alias cases 1")

source = methods(ast.parse((NEW / "data/entry_quotes.py").read_bytes()))
meta = source["_screen_metadata"]
require(meta, "known = labels.copy()", "if known.setdefault(address, label) != label:",
        "raise Unavailable('conflicting route labels')")
assert ast.unparse(meta.body[-1]) == "labels.update(known)"
require(source["_leg"], "_screen_metadata(data, src, dst, raw, out, {})",
        "alternate=retry, labels=labels", "labels if labels is not None else {}")
require(source["enrich_quotes"], "labels: dict[str, str] = {}")
assert ast.unparse(source["enrich_quotes"]).count("labels=labels") == 2

# Independent equivalence check on accepted bridge hops only. Rejected attempts
# never contribute labels to that pair. Digits encode distinct test key bytes.
V, C, L = "Raydium", "Raydium CP", "Raydium CLMM"
keys = {V: 3, C: 8, L: 4}
branches = {
    "pump replacement buy": (C, V), "pump replacement exit": (V, C),
    "three-hop replacement": (C, V), "excess impact": (V, C), "fee floor": (V, C),
    "narrow filters": (V, L), "mixed detour": (C, V),
}
for case, (buy, sale) in branches.items():
    for source_kind, ids, expected_consistent in (
        ("old", (3, 3), False), ("repaired", (keys[buy], keys[sale]), True),
        ("forced alias", (keys[buy], keys[buy]), False)):
        consistent = ids[0] != ids[1] or buy == sale
        assert consistent == expected_consistent, (case, source_kind)
print("Independent accepted-hop comparisons", 3 * len(branches), "on", len(branches), "fixture branches")
minimum = (415000 - 415) * 9926 // 10000
assert 420000 * 95 // 100 + 6000 <= minimum < 500000 * 95 // 100 + 6000
print("Reverse retry minimum", minimum, "clears 405000 and fails 481000")
