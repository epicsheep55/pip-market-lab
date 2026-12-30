"""Independent supplemental arithmetic. Prior evidence is read only."""
from decimal import Decimal as D
from hashlib import sha256
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parent
UNIT = D("0.000001")
LAMPORT = D("0.000000001")
CAP = D(".82")
BUFFER = D(".97")
RATIO = D(".85")


def original():
    for line in (ROOT/"SHA256SUMS").read_text().splitlines():
        digest,name = line.split("  ")
        assert sha256((ROOT/name).read_bytes()).hexdigest()==digest
    return json.loads((ROOT/"proof.json").read_text())


def deposit(size):
    return (128+size)*2575


def accounted(width,prior):
    # This is a hypothetical complete accounting treatment, absent from the app.
    lamport = 60*LAMPORT
    sell_fee = 50000*lamport
    extra = deposit(160)*lamport
    actual = (deposit(width)+50000)*lamport + extra
    reserved = actual + deposit(165)*lamport
    selected = int((CAP-reserved)/UNIT)
    upper = int((CAP-actual)/UNIT)
    def margin(p):
        principal = p*UNIT
        return principal*BUFFER - sell_fee - (principal+actual)*RATIO
    def qualifies(p):
        principal = p*UNIT
        return D(".42")<=principal and principal+actual<=CAP and margin(p)>0 and (
            principal-2*sell_fee >= D(".95")*principal)
    lo, hi = 420000, upper
    assert not qualifies(lo) and qualifies(hi)
    while hi-lo>1:
        mid = (lo+hi)//2
        if qualifies(mid):
            hi=mid
        else:
            lo=mid
    assert not qualifies(hi-1) and qualifies(hi) and qualifies(hi+1)
    assert qualifies(upper) and not qualifies(upper+1)
    assert selected<hi and margin(selected)<0
    assert selected*UNIT+reserved<=CAP<(selected+1)*UNIT+reserved
    prior_row, = [r for r in prior["rows"] if r["sol"]==60 and r["target_bytes"]==width
                  and r["proposal_micro"]==820000 and r["new_accounts"]==1 and r["extra_bytes"]==160]
    assert (hi,upper)==(prior_row["low_micro"],prior_row["high_micro"])
    return dict(width=width,selected_micro=selected,first_micro=hi,last_micro=upper,
        lower_shortfall_micro=hi-selected,actual_entry_charges=actual,assumed_reserve=reserved,
        unspent_on_selection=CAP-(selected*UNIT+actual),strict_margins_usd={
            p:margin(p) for p in (selected,hi-1,hi,hi+1,upper,upper+1)})


def price_bands(prior):
    good=[]
    bad=[]
    impossible=[]
    for r in prior["rows"]:
        if r["extra_bytes"]:
            continue
        p=r["chosen_micro"]
        s=r["sol"]
        n=r["new_accounts"]
        width=r["target_bytes"]
        x=s*(50000+(deposit(width) if n else 0)+(deposit(165) if n==2 else 0))
        y=s*50000
        requirement=85*(p*1000+x)+100*y  # units of 10^-11 USD
        label=(s,r["proposal_micro"],width,n)
        if r["any_size"]=="none":
            impossible.append(label)
            continue
        # If 95% after fees passes, the reverse is larger than 97/103 of P.
        assert (95*p*1000+200*y)*103 > 9700*p*1000
        if 9700*p*1000 > 103*requirement:
            good.append(label)
            continue
        # Construct a six-decimal numerical counterexample, not a transaction.
        # At scan price $1, fresh mark $1.03, a near-boundary minimum lot is
        # attainable with the staged 75 bp upward rounding. Independently choose
        # a reverse minimum reaching the nominal cap on this same minimum lot.
        minimum=(97*p+102)//103
        returned=(97*p+99)//100
        buy_quote=minimum*10000//9925
        sell_quote=returned*10000//9925
        assert (buy_quote*9925+9999)//10000==minimum
        assert (sell_quote*9925+9999)//10000==returned
        assert 97*p<=103*minimum and 103*buy_quote<=103*p
        assert 97*minimum*103<=returned*10000 and sell_quote*10000<=103*minimum*103
        assert 100*(returned*1000-2*y)>=95*p*1000
        assert min(100000*returned,97000*p)>requirement
        assert minimum*100000<=requirement
        bad.append(dict(case=label,chosen_micro=p,
            buy_quote_atoms=buy_quote,buy_minimum_atoms=minimum,
            reverse_quote_micro=sell_quote,reverse_minimum_micro=returned,
            strict_margin_usd=D(minimum*100000-requirement)*D("1e-11")))
    assert (len(impossible),len(good),len(bad))==(14,34,6)
    return dict(key=["SOL_USD","plan_micro","target_bytes","new_owner_accounts"],
        impossible=impossible,sufficient_mark_conditional_on_95=good,
        admitted_price_band_counterexamples=bad)


if __name__=="__main__":
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and
            sys.dont_write_bytecode and sys.version_info[:2]==(3,12)):
        raise SystemExit("Use Python 3.12 -I -S -B")
    prior=original()
    proof=dict(accounted=[accounted(w,prior) for w in (165,170)],no_tracker=price_bands(prior))
    payload=(json.dumps(proof,default=lambda d: format(d,"f"),indent=2)+"\n").encode()
    if sys.argv[1:]==["--record"]:
        (ROOT/"accounted.json").write_bytes(payload)
    assert (ROOT/"accounted.json").read_bytes()==payload
    original()
    print("Verified both accounted charges, 54 no-tracker cases and six price counterexamples.")
