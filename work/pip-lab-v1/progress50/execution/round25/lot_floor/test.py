"""Read the decoder as data only. All route examples are synthetic."""
import ast
from pathlib import Path
import runpy

here = Path(__file__).resolve().parent
tree = ast.parse((here.parents[5] / "outputs/crypto_consensus/live/routes.py").read_bytes())
known = {n.targets[0].id: ast.literal_eval(n.value) for n in tree.body
         if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
         and n.targets[0].id in {"DEX_PROGRAM", "_MAX_STEPS"}}
assert known["_MAX_STEPS"] == 6
assert set(known["DEX_PROGRAM"]) == {
    "Raydium", "Raydium CLMM", "Raydium CP", "Pump.fun Amm"}
rule = runpy.run_path(str(here / "rule.py"))
check = rule["check"]
assert set(rule["_LABELS"]) == set(known["DEX_PROGRAM"])
cash, wrapped, spl, spl22, pump = [rule[k] for k in ("_CASH","_WRAPPED","_SPL","_SPL22","_PUMP")]
mint = "synthetic-candidate"


def sample(pairs, program=spl):
    def side(reverse):
        return {"steps": [{"label": label, "input_mint": b if reverse else a,
                           "output_mint": a if reverse else b} for label,a,b in
                          (reversed(pairs) if reverse else pairs)]}
    return dict(mint=mint,token_program=program,buy=side(False),sale=side(True))


good = [(pump,cash,mint)]
bridge = [("Raydium CP",cash,wrapped)]
via = bridge + [(pump,wrapped,mint)]
for label in known["DEX_PROGRAM"]:
    assert check(sample([(label,cash,mint)])) == ()
assert check(sample(via,spl22)) == ()
assert check(sample(bridge*5 + via[1:],spl22)) == ()
assert check(sample(good*2)) == ()
invalid = [
    (sample([]),"steps"), (sample(good*7),"steps"), (sample(bridge),"candidate"),
    (sample([(pump,cash,wrapped)] + via[1:]),"bridge"),
    (sample([("Orca",cash,mint)]),"label"), (sample([(pump+" ",cash,mint)]),"label"),
    (sample([([],cash,mint)]),"label"), (sample([(pump,"unrelated",mint)]),"hop"),
    (sample(good*2,spl22),"token22"), (sample([("Raydium",cash,mint)],spl22),"token22"),
    (sample([(pump,None,mint)]),"mints")]
for x, reason in invalid:
    for side in ("buy","sale"):
        mixed = sample(good,x["token_program"])
        mixed[side] = x[side]
        assert check(mixed) == (side+"_venue_"+reason,)
for side in ("buy","sale"):
    for bad in (None, {}, {"steps": True}, {"steps":[None]}, {"steps":[{}]}):
        x = sample(good)
        x[side] = bad
        assert check(x)[0].startswith(side+"_venue_")
assert check(None) and check({}) and check(sample(good,True))
assert check(dict(sample(good),buy=None,sale=None)) == ("buy_venue_missing","sale_venue_missing")
print("Venue labels and step count match static source. Synthetic side checks passed.")
