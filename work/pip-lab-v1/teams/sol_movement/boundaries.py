"""Independent, offline scalar arithmetic for the copied payer check only."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
COPY = HERE.parents[1] / "entry_clock" / "boundary3" / "scratch"
if not __debug__:
    raise RuntimeError("Assertion checks are required")


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def source_checks():
    # Read plain text only. Confirm the ordering before doing any arithmetic.
    assert digest(HERE/"Plan.md") == "5fc21fad3ee1c436e1c9bfdc7fabff12dfcd216b0bbf0322af56ad82343481c2"
    pins = {}
    for f in ["live/preflight.py", "live/routes.py", "live/session.py", "live/exchange.py",
              "live/tokens.py", "live/orders.py", "live/rpc.py", "live/admission.py",
              "tests/test_balance_integration.py", "tests/test_preflight.py", "docs/DESIGN.md"]:
        pins[f] = digest(COPY/f)
    src = (COPY/"live/preflight.py").read_text("utf8")
    assert src.count('"Unexpected SOL movement"') == 1
    parts = ['sol == _u(balances["lamports"])', 'sum(rents[size] for size in sizes.values())',
             'cost = _u(cost, 1, FEE_CAP)', 'sol - cost - rent >= GAS_RESERVE',
             'simulated["err"] is None', 'if simulated.get("fee") is not None:',
             '_account(after[0], SYSTEM, 0, 0)[0] == sol - rent - cost',
             '"Unexpected SOL movement"', '"Unexpected token account rent change"',
             '"Unexpected token movement or slippage"', 'last_height - height <= 200']
    locations = [src.index(s) for s in parts]
    assert locations == sorted(locations)
    for item in ['FEE_CAP = 50_000','RENT_CAP = 5_000_000','GAS_RESERVE = 1_000_000',
                 'ceiling = first + 80', 'addresses = [owner, *(ata(owner, m, programs[m]) for m in mints)]']:
        assert item in src
    session = (COPY/"live/session.py").read_text("utf8")
    assert session.count('"Unexpected SOL movement": "The trial swap would move unexpected SOL"') == 1
    assert session.index('checked = await check_order(') < session.index('await submit(')
    receipt = (COPY/"live/orders.py").read_text("utf8")
    assert 'receipt["lamports_delta"] == -pending["fee"] - pending["rent"]' in receipt
    return pins


U64 = 2**64-1
FLOOR = 1_000_000
MOVEMENT = "payer_mismatch"
NEXT = "continue_checks"


def integer(value, low, high=U64):
    return type(value) is int and low <= value <= high


def gate(before, fee, deposits, after, *, prior=None, context=(100,100,104,105,108),
         simulation_ok=True, reported=None, token_deposits_match=True, token_moves_match=True):
    """Selected guard ordering, no transaction, RPC or app types. Context excludes unslotted rent."""
    if not integer(before,1) or not all(integer(s,1) for s in context):
        return "invalid"
    if any(left > right for left,right in zip(context,context[1:])) or context[-1]>context[0]+80:
        return "context"
    if prior is not None and prior != before:
        return "earlier_native_changed"
    if any(not integer(cost,1,5_000_000) for cost in deposits) or sum(deposits)>5_000_000:
        return "invalid_deposits"
    if not integer(fee,1,50_000):
        return "invalid_fee"
    expected = before - sum(deposits) - fee
    if expected < FLOOR:
        return "gas_floor"
    if not simulation_ok:
        return "simulation_failed"
    if reported is not None and not integer(reported,0):
        return "invalid_reported_fee"
    if reported is not None and reported != fee:
        return "reported_fee_disagrees"
    if not integer(after,1):
        return "invalid_after"
    if after != expected:
        return MOVEMENT
    if not token_deposits_match:
        return "token_deposit_mismatch"
    if not token_moves_match:
        return "token_mismatch"
    return NEXT


def sweep():
    count, status = 0, Counter()
    for fee, width, bridge, side in product([1,21000,50000], [165,170], [False,True],
                                          ["buy_new","buy_existing","sale_existing"]):
        new = side == "buy_new"
        candidate = 754475 if width==165 else 767350
        # One value per newly created account, even for two equal sizes.
        deposits = ([candidate] if new else []) + ([754475] if bridge else [])
        spend = fee + candidate*new + 754475*bridge
        for headroom, error, report in product([-1,0,1,10_000_000], [-1,0,1], [fee,None]):
            before = FLOOR + spend + headroom
            after = FLOOR + headroom + error
            observed = gate(before,fee,deposits,after,reported=report)
            balanced = before - after - fee == candidate*new + 754475*bridge
            expected = ("gas_floor" if headroom<0 else NEXT if balanced else MOVEMENT)
            assert observed == expected
            count += 1
            status[observed] += 1
    return dict(rows=count, outcomes=status)


def ordering():
    f, a, b = 21000, 767350, 754475
    base = (12000000,f,[a,b],12000000-f-a-b)
    exact = base[-1]
    checks = {}

    def test(key, expected, args=base, **kw):
        observed = gate(*args,**kw)
        assert observed == expected, (key,observed,expected)
        checks[key] = observed

    for tag, delta in [("one_less",-1), ("equal",0), ("one_more",1)]:
        test("rent_cap_"+tag, NEXT if delta<=0 else "invalid_deposits",
             (12_000_000,f,[2500000,2500000+delta],7000000-f-delta))
        test("fee_cap_"+tag, NEXT if delta<=0 else "invalid_fee",
             (12_000_000,50000+delta,[],11950000-delta))
        test("context_"+tag, NEXT if delta<=0 else "context",context=(100,120,160,175,180+delta))
        test("post_"+tag, NEXT if delta==0 else MOVEMENT, (*base[:-1],exact+delta))
    test("fee_zero","invalid_fee",(12_000_000,0,[],12_000_000))
    test("deposit_zero","invalid_deposits",(12_000_000,f,[0],12_000_000-f))
    test("out_of_order","context",context=(100,128,127,129,130))
    test("prior_diff","earlier_native_changed",prior=12_000_001)
    test("invalid_bool","invalid_after",(*base[:-1],True))
    test("invalid_zero","invalid_after",(*base[:-1],0))
    test("invalid_u64","invalid_after",(*base[:-1],U64+1))
    test("invalid_fee_field","invalid_reported_fee",reported=True)
    test("fee_precedes_native","reported_fee_disagrees",(*base[:-1],exact-1),reported=f+1)
    test("sim_failure_precedes_fee","simulation_failed",(*base[:-1],exact-1),reported=f+1,simulation_ok=False)
    test("native_precedes_token",MOVEMENT,(*base[:-1],exact+1),token_deposits_match=False,token_moves_match=False)
    test("deposit_precedes_amount","token_deposit_mismatch",token_deposits_match=False,token_moves_match=False)
    test("token_after_native","token_mismatch",token_moves_match=False)
    test("gas_before_success", "gas_floor",(FLOOR+f-1,f,[],FLOOR+1))
    return checks


def ambiguities():
    # Inputs are made-up changes to an otherwise fixed synthetic balance sheet.
    B,F,R = 12_000_000,21_000,754_475
    cases = []
    for label,drift,fee_change,rent_change,extra in [
        ("baseline",0,0,0,0),
        ("different_start_less",-1,0,0,0),
        ("extra_debit",0,0,0,1),
        ("extra_setup_cost",0,0,1,0),
        ("different_start_more",1,0,0,0),
        ("credit",0,0,0,-1),
        ("omitted_fee_field_and_fee_diff",0,1,0,0),
        ("setup_already_done_by_someone_else",0,0,-R,0),
        ("deposit_sized_unrelated_credit",R,0,0,0),
        ("additional_unmodeled_cost",0,0,0,R),
        ("deposit_sized_earlier_debit",-R,0,0,0),
        ("offset_start_and_debit",1,0,0,1),
        ("setup_already_paid_by_same_payer",-R,0,-R,0),
        ("offset_hypothetical_fee_and_credit",0,1,0,-1),
    ]:
        sim_start = B + drift
        sim_end = sim_start - (F+fee_change) - (R+rent_change) - extra
        residual = sim_end - (B-F-R)
        cash_fall = B - sim_end
        assert residual == drift - fee_change - rent_change - extra == F + R - cash_fall
        # Keep the quoted fee authoritative. An inconsistent declared fee is tested separately.
        reported = None if fee_change else F
        decision = gate(B,F,[R],sim_end,reported=reported)
        assert (decision == MOVEMENT) == (residual != 0)
        same_start_residual = sim_end - sim_start + F + R
        assert residual == drift + same_start_residual
        cases.append(dict(example=label, after=sim_end, residual=residual,
                          change_from_known_same_start=same_start_residual,
                          reported_fee=reported, native_only=decision))
    for i,j in [(1,2),(2,3),(4,5),(7,8),(9,10),(0,11),(0,12)]:
        assert cases[i]["after"] == cases[j]["after"] and cases[i]["reported_fee"]==cases[j]["reported_fee"]
    counts = Counter(row["residual"] for row in cases)
    return dict(finalized_before=B,expected_fee=F,expected_deposit=R,expected_after=B-F-R,
                cases=cases, same_residual_counts=counts)


def main():
    proof = dict(source=source_checks(), scope=digest(HERE/"Plan.md"), code=digest(Path(__file__)),
                 sweep=sweep(), tests=ordering(), collisions=ambiguities(),python=list(sys.version_info[:2]))
    data = (json.dumps(proof,indent=2,sort_keys=True)+"\n").encode("ascii")
    output = HERE/"Checks.json"
    if output.exists():
        assert output.read_bytes() == data
    else:
        with output.open("xb") as h:
            h.write(data)
    print(proof["sweep"],len(proof["tests"]),len(proof["collisions"]["cases"]),sha256(data).hexdigest())


if __name__ == "__main__":
    main()
