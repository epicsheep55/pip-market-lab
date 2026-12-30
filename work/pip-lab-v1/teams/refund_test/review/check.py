"""Offline arithmetic only. Read the named public source files as text, never import them."""
import hashlib
import json
import sys
from decimal import Decimal as D, ROUND_CEILING
from pathlib import Path

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parents[4] / "outputs" / "crypto_consensus"
U = 1_000_000
L = D("0.00000006129")
FEE = 50_000
A, B = 754_475, 767_350
PRINCIPAL, SALE = 620_000, 635_000
F, BUY, GROSS = FEE*L, D(PRINCIPAL)/U, D(SALE)/U


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def public_sources():
    # Static excerpts used for falsification. These assertions never execute application code.
    checks = {
        "core/limits": [(46, 'capital * Decimal(".05")'), (47, 'capital * Decimal(".10")')],
        "live/routes": [(143,"Only idempotent ATA creation allowed"),
                        (155,'payload.get("cleanupInstruction") is None'),
                        (156,"Extra Jupiter instructions refused")],
        "live/preflight": [(32,"FEE_CAP = 50_000"), (143,"token.close_authority is None"),
                           (156,"token.is_native + token.amount"), (209,"*route.setup, route.swap"),
                           (303,"sum(rents[size] for size in sizes.values()), 0, RENT_CAP"),
                           (328,"sol - rent - cost"), (337,"expected == lamports"),
                           (339,"deltas.get(WSOL, 0) == 0")],
        "live/admission": [(188,"cap - (FEE_CAP + rent)"), (274,"rent=reservation"),
                           (338,'numerator * D("1.03")'), (345,"0 <= rent <= RENT_CAP"),
                           (386,"debit + (fee + rent)"), (393,"fee + FEE_CAP"),
                           (396,'D(".97")'), (398,'net_exit > cost * D(".85")')],
        "live/orders": [(35,'order.action in ("BUY", TP1, TP2, *STOPS)'),
                        (48,'row is None or not row["raw"]'), (127,'"rent": p.rent'),
                        (173,'return "pending"'), (194,'== -receipt["fee"]'),
                        (207,'== -pending["fee"] - pending["rent"]'), (210,"book.apply(")],
        "live/exchange": [(80,"ata_size(TOKEN_PROGRAM), ata_size(program)"),
                          (88,"sum(amounts[n] for n in sizes)"), (191,"WSOL in tokens"),
                          (250,"_check_return_accounts")],
        "live/book": [(94,'lot["raw"] / lot["original"]'), (103,'value <= cost * D(".85")'),
                      (115,'lot["raw"] if action in STOPS'), (124,"_cash_value(state) + reserve"),
                      (167,"equity + debits"), (431,'row.get("raw")'), (466,'lamports=min(lamports'),
                      (525,"retired_usdc="), (548,'now >= s["cooldown"]'), (601,'lot["basis"]'),
                      (629,'D(s["realized"]) - fee_usd'),(673,"rent = -native - fee"),
                      (689,'amount - sol_delta'), (699,'-rent <= lot["rent"]'),
                      (703,"amount + sol_delta"), (707,'lot["rent"] += rent'),
                      (715,'del s["lots"][mint]'),(716,'now + COOLDOWN')],
        "live/ledger": [(29,'_ACTIONS = ("BUY"'), (99,"rent = -native - fee"),
                        (118,'rent == _integer(pending["rent"]'), (150,"rent_debit_lamports")],
        "live/session": [(193,"Outside budget"), (489,"checked.prepared.rent <= reserve"),
                         (495,"checked.prepared.fee + checked.prepared.rent")],
        "live/rpc": [(149,'info.get("closeAuthority") is None'),
                     (231,"after[i] == 0 for i in pre - post"), (232,"after[0] - before[0]"),
                     (397,'self.call("getTransaction"'), (398,'"commitment": "finalized"')],
        "live/tokens": [(29,"SPL_SIZE = 165"),(32,"SPL_SIZE + len(IMMUTABLE_OWNER)"),
                        (50,"mint in (USDC, WSOL)"), (55,"ATA_2022_SIZE")],
    }
    evidence = {}
    for rel, anchors in checks.items():
        raw = (PUBLIC / (rel + ".py")).read_bytes()
        lines = raw.decode("utf-8-sig").splitlines()
        for index, required in anchors:
            assert required in lines[index-1], (rel,index)
        evidence[rel+".py"] = dict(sha256=sha(raw), lines=[n for n,_ in anchors])
    return evidence


def micros_ceiling(usd):
    return int((usd*U).to_integral_value(rounding=ROUND_CEILING))


def numbers():
    accounts = {}
    for label,rent in [("reuse",0),("classic",A),("newer",B),("classic_pair",A+A),("mixed",A+B)]:
        basis = BUY+L*rent+F
        stop = basis*D(".85")
        entry_mark = int((stop+F)*U)+1
        assert D(entry_mark-1)/U-F <= stop < D(entry_mark)/U-F
        pnl = GROSS-F-basis
        passes_cap = BUY*D(".97")-F > stop
        assert passes_cap == (rent < 2*A)
        assert pnl + L*rent == GROSS-BUY-2*F
        accounts[label] = dict(deposit_lamports=rent, deposit_value=L*rent, basis=basis,
            hard_stop_at_or_below=stop, first_opening_mark_micro=entry_mark,
            mark_cap_can_clear=passes_cap, no_refund_result=pnl)
    one = accounts["classic"]
    assert [accounts[x]["first_opening_mark_micro"] for x in accounts] == [
        532670,571975,572646,611281,611952]
    assert accounts["reuse"]["hard_stop_at_or_below"] < D(".55") <= one["hard_stop_at_or_below"]
    assert one["hard_stop_at_or_below"]*D("1.03") < GROSS
    assert D(".55") <= one["hard_stop_at_or_below"] < D(".55")+L*A
    # Exact $8, initial and current equity equal. This is the balance profile only.
    lower, upper = D(8)*D(".05"), D(8)*D(".10")
    ceilings = [int((upper-L*(r+FEE))*U) for r in (5000000,A+A,A+B)]
    assert ceilings == [490485,704451,703662]
    assert lower < D(ceilings[0])/U < BUY < D(ceilings[1])/U
    assert lower+L*(5000000+FEE) <= upper
    reverse = micros_ceiling(BUY*D(".95")+2*F)
    assert reverse == 595129
    return dict(fee=F, min_at_eight=lower, max_at_eight=upper,
                initial_classic_mixed_principal_ceilings=ceilings,
                first_reverse_micro=reverse, accounts=accounts)


def exits(accounts):
    lot = accounts["classic"]["basis"]
    first, last = D("0.310000"), D("0.325000")
    assert first + last == GROSS
    portion = lot*4/8
    sold_first, sold_last = first-F-portion, last-F-portion
    remaining = lot-portion
    assert sold_first+sold_last == GROSS-lot-2*F
    # A single account remains in its entirety even after half the lot sells.
    partial_cash = first-lot-F
    assert sold_first-remaining == partial_cash
    assert first-F < portion*D("1.2")
    tp1_min = micros_ceiling(portion*D("1.2")+F)
    assert tp1_min == 404649
    assert D(tp1_min-1)/U-F < portion*D("1.2") <= D(tp1_min)/U-F
    closed = accounts["classic"]["no_refund_result"]
    assert closed == D("-0.03737077275")
    reuse = closed+accounts["reuse"]["no_refund_result"]
    assert reuse == 2*(GROSS-BUY)-4*F-L*A
    assert sold_first+sold_last+L*A-F == D(".002742")
    # A finalized failed sale would spend one fee but preserve the units.
    return dict(no_refund=closed, repeat_same_account_total=reuse,
                held_on_reuse=L*A, repeat_after_one_return=reuse+L*A-F,
                partial=dict(first_pnl=sold_first, first_cash_change=partial_cash,
                             remaining_basis=remaining, first_held_deposit=L*A, remaining_units=4,
                             minimum_first_tp1_micro=tp1_min, first_tp1_allowed=False,
                             last_pnl=sold_last, sum_pnl=sold_first+sold_last,
                             after_separate_return=sold_first+sold_last+L*A-F),
                missing_sale=dict(units_last_confirmed=8, cash_change_last_confirmed=-lot,
                                  finalized_sale=None, exit_fee=None, round_trip=None,
                                  deposit_last_confirmed=L*A),
                failed_sale=dict(units_after_failure=8, cash_change=-lot-F,
                                 failed_fee_pnl=-F, round_trip=None, deposit_held=L*A))


def extra_native():
    cases = {}
    for credit in (0,A,25000,A+1):
        native = credit-FEE
        inferred = -native-FEE
        assert inferred == -credit
        exact = native == -FEE  # No new account reserved on this sale.
        assert exact == (credit == 0)
        assert (inferred == 0) == exact
        cases[str(credit)] = dict(native_delta=native, inferred_rent=inferred,
            matches_reservation=exact, archive_rent_matches=exact,
            isolated_final_lot_refund_bound=(0 <= credit <= A),
            isolated_half_lot_refund_bound=(credit == 0),
            isolated_reused_lot_refund_bound=(credit == 0),
            owner_cash_if_received=GROSS-BUY+L*(native-FEE-A))
    assert cases["25000"]["native_delta"] < 0 and not cases["25000"]["matches_reservation"]
    assert cases[str(A)]["native_delta"] == 704475
    # A fee-only comparison can match despite a redirected return, but simulation
    # must independently reject disappearance of a previously writable account.
    assert 0-FEE == cases["0"]["native_delta"]
    return cases


def separate(accounts):
    # Synthetic, already verified outcomes. No operation or request is constructed here.
    original = accounts["classic"]["no_refund_result"]
    returned = original + (A-FEE)*L
    diverted = original - F
    assert returned == GROSS-BUY-3*F == D(".0058065")
    assert diverted == D("-.04043527275")
    # Ordinary observation clamps increases and separates outflows. Assume no extra funds.
    refresh_credit = min(0,A-FEE)
    refresh_redirect = min(0,-FEE)
    assert refresh_credit == 0 and refresh_redirect*L+F == 0
    gas_reassignment = micros_ceiling((A-FEE)*L)
    assert gas_reassignment == 43178
    mixed = accounts["mixed"]["no_refund_result"]
    one_return = mixed+(B-FEE)*L
    both_returns = one_return+(A-FEE)*L
    assert one_return == GROSS-BUY-3*F-A*L
    assert both_returns == GROSS-BUY-4*F
    # Distinct account records by original deposit. Replaying an identical event
    # contributes nothing, and two separate accounts can have equal face values.
    records = [("target",1,A),("target",1,A),("bridge",1,A)]
    seen = set()
    totals = []
    for role,creation,amount in records:
        seen.add((role,creation,amount))
        totals.append(sum(v for _,_,v in seen))
    assert totals == [A,A,2*A]
    return dict(separate_owner_net=(A-FEE)*L, owner_cash_after_return=returned,
        owner_change_if_redirected=diverted, managed_realized_after_either=original,
        managed_equity_change_owner=original, managed_equity_change_redirect=original-F,
        external_debit_after_redirect=F, gas_reassignment_min_retired_micro=gas_reassignment,
        mixed_after_170_return=one_return, mixed_165_still_held=L*A,
        mixed_after_two_separate_returns=both_returns,
        classic_target_repeat_then_distinct_bridge_lamports=totals)


def attribution():
    # Evidence labels for hypothetical receipts, never a source of permissions.
    # Exact recovery of the originally tracked deposit only. Unrelated extras
    # require independent attribution even when the native balance change matches.
    fields = ("source_matched","confirmed","destination_matches","principal_known",
              "account_gone","observed_owner_delta_matches","not_already_counted")
    tests = {}
    for omitted in (*fields, None):
        evidence = {field: field!=omitted for field in fields}
        credit = A if all(evidence.values()) else 0
        assert (credit>0) == (omitted is None)
        tests[omitted or "complete"] = credit
    # The same owner's native change has two possible explanations.
    flows = [(A,0),(0,A)]
    effects = [(recovery+other-FEE,recovery) for recovery,other in flows]
    assert effects[0][0] == effects[1][0] and effects[0][1] != effects[1][1]
    return dict(missing_one_field_lamports=tests,
        matching_owner_deltas_with_different_principal=effects,
        observed_permission_to_close=False)


def run():
    source = public_sources()
    amounts = numbers()
    accounts = amounts["accounts"]
    return {"inputs":dict(sol_usd="61.29",usdc_usd="1",principal_micro=PRINCIPAL,
                    gross_micro=SALE,fee_lamports=FEE,units=8),
            "assumptions":"Independent arithmetic in USD. All outcomes synthetic.",
            "sources":source, "anchors":sum(len(x["lines"]) for x in source.values()),
            "opening":amounts, "exits":exits(accounts), "same_sale":extra_native(),
            "later":separate(accounts), "attribution":attribution(),
            "observations":0,"transactions":0}


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated and
            sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit("Use Python 3.12 -I -B -S")
    result = run()
    proof = (json.dumps(result,sort_keys=True,indent=2,default=lambda v: format(v,"f"))+"\n").encode()
    if sys.argv[1:] == ["--write"]:
        (HERE/"proof.json").write_bytes(proof)
    assert (HERE/"proof.json").read_bytes() == proof
    files = ["Scope.md","check.py","proof.json","Review.md"]
    receipt = "".join(sha((HERE/f).read_bytes())+"  "+f+"\n" for f in files).encode()
    if sys.argv[1:] == ["--write"]:
        (HERE/"SHA256SUMS").write_bytes(receipt)
    assert (HERE/"SHA256SUMS").read_bytes() == receipt
    print("Reproduced synthetic arithmetic and",result["anchors"],"line checks in 11 public source files.")
