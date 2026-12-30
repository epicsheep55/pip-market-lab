"""Compare static evidence and independent synthetic totals. No program imports."""
from decimal import Decimal as D
from hashlib import sha256
import json
from pathlib import Path
import sys

root=Path(__file__).resolve().parent
if not __debug__ or sys.version_info[:2]!=(3,12):
    raise SystemExit("Run Python 3.12 with assertions enabled")


def read(path):
    return json.loads((root/path).read_bytes())


def verify_list(name):
    for line in (root/name).read_text().splitlines():
        digest,path=line.split(maxsplit=1)
        assert sha256((root/name).parent.joinpath(path).read_bytes()).hexdigest()==digest


proof=read("proof.json")
review=read("review/proof.json")
source=read("source.json")
verify_list("review/SHA256SUMS")
matches=0


def same(a,b):
    global matches
    if isinstance(a,bool) or isinstance(b,bool) or a is None or b is None:
        assert a is b, (a,b)
    else:
        assert D(a)==D(b), (a,b)
    matches+=1


for trial in proof["opening"]:
    label=trial["setup"] if trial["setup"]!="existing" else "reuse"
    expected=review["opening"]["accounts"][label]
    for k,j in [("basis","basis"),("stop","hard_stop_at_or_below"),
                ("deposit_lamports","deposit_lamports"),("min_entry_mark_micro","first_opening_mark_micro"),
                ("optimistic_85_pass","mark_cap_can_clear")]:
        same(trial[k],expected[j])
    same(D(".55")<=D(trial["stop"]),label!="reuse")

s={x["case"]:x for x in proof["scenarios"]}
later=review["later"]
exits=review["exits"]
for name,field in [("external_owner","owner_cash_after_return"),
                   ("external_other","owner_change_if_redirected"),
                   ("mixed_target_only","mixed_after_170_return")]:
    same(s[name]["payer_liquid_delta"],later[field])
for name,field in [("existing","reuse"),("new","classic"),("mixed","mixed")]:
    same(s[name]["payer_liquid_delta"],review["opening"]["accounts"][field]["no_refund_result"])
for name,field in [("external_owner","managed_equity_change_owner"),
                   ("external_other","managed_equity_change_redirect")]:
    same(s[name]["managed_liquid_delta"],later[field])
    same(s[name]["booked_realized_to_date"],later["managed_realized_after_either"])
same(s["external_other"]["external_debits_usd"],later["external_debit_after_redirect"])
same(s["repeat_reuse"]["payer_liquid_delta"],exits["repeat_same_account_total"])
same(s["new"]["booked_realized_to_date"],exits["no_refund"])
same(s["failed_sale"]["payer_liquid_delta"],exits["failed_sale"]["cash_change"])
same(s["failed_sale"]["booked_realized_to_date"],exits["failed_sale"]["failed_fee_pnl"])
same(s["failed_sale"]["last_confirmed_raw"],exits["failed_sale"]["units_after_failure"])
same(s["missing_sale"]["last_confirmed_raw"],exits["missing_sale"]["units_last_confirmed"])
same(s["missing_sale"]["payer_liquid_delta"],exits["missing_sale"]["round_trip"])
same(s["partial_open"]["payer_liquid_delta"],exits["partial"]["first_cash_change"])
same(s["partial_open"]["booked_realized_to_date"],exits["partial"]["first_pnl"])
same(s["partial_open"]["remaining_basis"],exits["partial"]["remaining_basis"])
same(s["partial_final"]["events"][-1]["booked_pnl"],exits["partial"]["last_pnl"])
same(s["partial_final"]["booked_realized_to_date"],exits["partial"]["sum_pnl"])
same(proof["opening"][1]["min_first_half_micro"],exits["partial"]["minimum_first_tp1_micro"])
same(proof["comparison"]["outside_owner_credit"],later["separate_owner_net"])
same(proof["comparison"]["optional_gas_retired_micro"],later["gas_reassignment_min_retired_micro"])
native={r["case"]:r for r in proof["native"]}
for name in ("normal","full_owner","small_credit","one_over_lot","not_final"):
    trial=native[name]
    expected=review["same_sale"][str(trial["credit"])]
    for k,j in [("native_delta","native_delta"),("inferred_rent","inferred_rent"),
                ("matches_reserved_delta","matches_reservation")]:
        same(trial[k],expected[j])
    same(trial["passes_book_rent_clause"],expected[
        "isolated_final_lot_refund_bound" if trial["final_units"] else "isolated_half_lot_refund_bound"])
initial_matches=matches

for r in proof["scenarios"]:
    # Convert the summed native change once. Compare to the recorded USD result.
    events=r["events"]
    raw=sum(e["usdc_change"] or 0 for e in events)
    sol=sum(e["lamport_change"] or 0 for e in events)
    assert raw==r["last_confirmed_usdc_delta"]
    if r["status"]=="unresolved":
        assert r["managed_liquid_delta"] is None and r["payer_liquid_delta"] is None
        assert events[-1]["lamport_change"] is None and events[-1]["usdc_change"] is None
    else:
        assert D(raw)/10**6 + D(sol)*D("0.00000006129")==D(r["payer_liquid_delta"])
        assert (D(r["booked_realized_to_date"])-D(r["remaining_basis"])
                ==D(r["managed_liquid_delta"])+D(r["external_debits_usd"]))
assert s["missing_close"]["booked_realized_to_date"]==s["new"]["booked_realized_to_date"]
assert s["missing_remainder"]["remaining_basis"]==s["partial_open"]["remaining_basis"]
assert s["partial_open"]["last_confirmed_setup_lamports"]==s["new"]["last_confirmed_setup_lamports"]
assert s["repeat_reuse"]["last_confirmed_setup_lamports"]==754475
assert s["repeat_recreate"]["last_confirmed_setup_lamports"]==754475
assert all(not r["close_supported"] for r in proof["native"])
assert native["offset"]["native_delta"]==native["normal"]["native_delta"]==native["elsewhere"]["native_delta"]
assert not native["offset_with_prepared_new"]["matches_reserved_delta"]
assert not native["exact_fee_credit"]["matches_reserved_delta"]
assert native["new_at_exit"]["matches_reserved_delta"]
assert s["supplement"]["booked_realized_to_date"]==s["partial_final"]["booked_realized_to_date"]
assert [x["isolated_trigger_and_net_pass"] for x in proof["trigger"]]==[False,False,True,True]
assert (len(s),len(native),len(proof["trigger"]),len(proof["opening"]))==(16,10,4,3)
verify_list("review/Split.sha256")
extra=read("review/split.json")
other=extra["other"]
same(proof["comparison"]["optional_budget_change"],other["optional_equity_effect"])
same(proof["comparison"]["optional_gas_retired_micro"],other["gas_retirement_micro"])
for case,label in (("repeat_recreate","recreate"),("mixed_bridge_only","mixed_bridge_only")):
    same(s[case]["payer_liquid_delta"],other[label]["owner_change"])
    same(s[case]["booked_realized_to_date"],other[label]["managed_realized"])
    same(D(s[case]["last_confirmed_setup_lamports"])*D("0.00000006129"),other[label]["held"])
same(D(s["repeat_reuse"]["payer_liquid_delta"])-D(s["repeat_recreate"]["payer_liquid_delta"]),
     other["recreate"]["reuse_difference"])
split=extra["split"]
first,last=proof["trigger"][-2:]
fee=D("0.0030645")
half=D(proof["opening"][1]["basis"])/2
same(half,split["half_basis"])
same(D(first["minimum_micro"])/10**6-fee,split["first_min_net"])
same(half*D("1.2"),split["min_tp_net"])
same(half*D(".85"),split["hard_stop"])
for branch,key in (("quoted","gross_micro"),("minimums","minimum_micro")):
    expected=split["branches"][branch]
    proceeds=D(first[key]+last[key])/10**6
    same(D(first[key])/10**6-fee-half,expected["first_realized"])
    same(D(last[key])/10**6-fee-half,expected["last_realized"])
    same(proceeds-2*fee-2*half,expected["before_return"])
    same(proceeds-4*fee-D(".62"),expected["after_separate_return"])
    if branch=="quoted":
        same(s["supplement"]["booked_realized_to_date"],expected["before_return"])

rate=D("0.00000006129")
ceilings=[int((D(".80")-rate*(50_000+n))*10**6) for n in (5_000_000,1_508_950,1_521_825)]
assert ceilings==review["opening"]["initial_classic_mixed_principal_ceilings"]
same((D(".62")*D(".95")+2*fee)*10**6,review["opening"]["first_reverse_micro"])
for name,details in review["sources"].items():
    assert source["files"][name]["sha256"]==details["sha256"]
summary=dict(public_files=source["file_count"], checked_lines=source["anchor_count"],
             independently_read_files=len(review["sources"]), overlapping_value_checks=matches,
             scenarios=len(s), native_delta_checks=len(native),trigger_cases=len(proof["trigger"]),
             entry_cases=len(proof["opening"]), principal_ceiling_micro=ceilings,
             first_reverse_micro=review["opening"]["first_reverse_micro"],
             observed_trades=0,observed_refunds=0, closure_implementation=False)
blob=(json.dumps(summary,indent=2,sort_keys=True)+"\n").encode()
out=root/"audit.json"
if sys.argv[1:]==["--write"] and not out.exists():
    with out.open("xb") as f:
        f.write(blob)
assert out.read_bytes()==blob
print(blob.decode())
