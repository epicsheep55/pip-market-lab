"""Independent PIP-55 supplement. Synthetic amounts and static checks only."""
from decimal import Decimal as D, ROUND_CEILING
from hashlib import sha256
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
PUBLIC = HERE.parents[4]/"outputs"/"crypto_consensus"
MICRO = 1_000_000
RATE = D("61.29") / 1_000_000_000
FEE = 50_000*RATE
OLD, NEW = 754_475*RATE, 767_350*RATE
BUY, SALE = D(".620000"), D(".635000")


def original():
    for line in (HERE/"SHA256SUMS").read_text().splitlines():
        digest, path = line.split("  ")
        assert sha256((HERE/path).read_bytes()).hexdigest() == digest
    # Verify the first review's source hashes and the supplementary anchor lines.
    for rel, info in json.loads((HERE/"proof.json").read_text())["sources"].items():
        assert sha256((PUBLIC/rel).read_bytes()).hexdigest() == info["sha256"]
    for name, n, anchor in [("exchange",24,"SLIPPAGE = 75"),
                            ("routes",365,"(10000 - slippage_bps) + 9999"),
                            ("admission",337,'D(".97")'),("admission",338,'D("1.03")'),
                            ("book",103,'cost * D(".85")'),("book",105,'D(".9")'),
                            ("book",522,"ROUND_CEILING"),("book",600,'D("1.2")')]:
        lines = (PUBLIC/"live"/(name+".py")).read_text(encoding="utf-8").splitlines()
        assert anchor in lines[n-1]


def split():
    basis = BUY+OLD+FEE
    half = basis/2
    original_mark, later_mark = D(".410"),D(".225")
    assert original_mark+later_mark == SALE
    assert 2*original_mark >= D("1.2")*basis
    assert later_mark <= D(".85")*half and later_mark <= D(".90")*original_mark
    minimums = []
    for gross in (original_mark,later_mark):
        exact = gross * D(".9925")*MICRO
        minimum = exact.to_integral_value(rounding=ROUND_CEILING)/MICRO
        assert minimum-1/D(MICRO) < exact/MICRO <= minimum
        assert D(".97")*gross <= minimum <= gross <= D("1.03")*gross
        minimums.append(minimum)
    assert minimums == [D(".406925"),D(".223313")]
    tp_requirement = half*D("1.2")
    margin = minimums[0]-FEE-tp_requirement
    assert margin == D(".00227673635")
    results = {}
    for name, cash in [("quoted",[original_mark,later_mark]),("minimums",minimums)]:
        first, last = [paid-half-FEE for paid in cash]
        full = first+last
        net = full+OLD-FEE
        assert full == sum(cash)-BUY-OLD-3*FEE
        assert net == sum(cash)-BUY-4*FEE
        assert first > 0 > last and full < 0 and (net > 0) == (name == "quoted")
        results[name] = dict(gross=cash, first_realized=first,last_realized=last,
                             before_return=full, after_separate_return=net)
    return dict(entry_basis=basis, half_basis=half, min_tp_net=tp_requirement,
                first_min_net=minimums[0]-FEE, margin=margin,
                hard_stop=half*D(".85"), trailing_if_first_peak=original_mark*D(".9"),
                second_trigger="hard stop first", branches=results)


def other_cases():
    returned = OLD-FEE
    retirement = int((returned*MICRO).to_integral_value(rounding=ROUND_CEILING))
    effect = returned-D(retirement)/MICRO
    assert retirement == 43178 and -D(1)/MICRO < effect <= 0
    gross_pnl = SALE-BUY
    booked = gross_pnl-OLD-2*FEE
    flows = [-BUY-OLD-FEE,SALE-FEE,returned,-BUY-OLD-FEE,SALE-FEE]
    assert sum(flows) == 2*gross_pnl-OLD-5*FEE == 2*booked+returned
    assert sum(flows) == D("-.03156427275")
    reuse = 2*gross_pnl-OLD-4*FEE
    assert reuse-sum(flows) == FEE
    mixed = gross_pnl-OLD-NEW-2*FEE
    mixed_return = mixed+returned
    assert mixed_return == gross_pnl-NEW-3*FEE == D("-.0412243815")
    return dict(net_external_return=returned, gas_retirement_micro=retirement,
                optional_equity_effect=effect,
                recreate=dict(flows=flows, owner_change=sum(flows), managed_realized=2*booked,
                              held=OLD, reuse_difference=reuse-sum(flows)),
                mixed_bridge_only=dict(managed_realized=mixed,owner_change=mixed_return,held=NEW))


if __name__ == "__main__":
    if not (__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated and
            sys.dont_write_bytecode and sys.flags.no_site):
        raise SystemExit("Use Python 3.12 -I -B -S")
    original()
    value = {"split":split(),"other":other_cases(),"observed_fills":0}
    blob = (json.dumps(value,sort_keys=True,indent=2,default=lambda d: format(d,"f"))+"\n").encode()
    write = sys.argv[1:] == ["--write"]
    if write:
        (HERE/"split.json").write_bytes(blob)
    assert (HERE/"split.json").read_bytes() == blob
    names = ["../Challenge.md","SHA256SUMS","Split-scope.md","split.py","split.json","Split.md"]
    sums = "".join(sha256((HERE/n).read_bytes()).hexdigest()+"  "+n+"\n" for n in names).encode()
    if write:
        (HERE/"Split.sha256").write_bytes(sums)
    assert (HERE/"Split.sha256").read_bytes() == sums
    original()
    print("Verified two split outcomes, gas, recreation, bridge-only return and original hashes.")
