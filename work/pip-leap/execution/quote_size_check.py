"""Isolated arithmetic on seven public 25 USDC rows plus separate synthetic checks."""
from collections import Counter
from fractions import Fraction as F
from pathlib import Path
from math import ceil, floor
import csv
P, FIX, K, D = 723662, 6129, F(499,500), 10**7
T = P+FIX


def settle(step,dec=None,mid=False):
    scale = 1 if dec is None else 10**(dec-6)
    base = P*K if dec is None else F(floor(P*K*scale),scale)
    gross = base*F(D+step,D)
    return floor((floor(gross) if mid else gross)*K)


def check():
    path=Path(__file__).resolve().parents[3]/"outputs"/"Pip-Quote-Sample.csv"
    with path.open(encoding="utf-8-sig",newline="") as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==len({r["mint"] for r in rows})==7
    assert Counter(r["scan_cycle"] for r in rows)=={"54":3,"53":3,"52":1}
    assert len({r["sample_start_utc"] for r in rows})==1
    for r in rows:
        p, y = F(r["input_usdc"]),F(r["reverse_quote_usdc"])
        assert p==25 and int(r["token_atomic_units"])>0
        assert (p-y)*100/p==F(r["gap_pct"])
        assert r["buy_fee_bps"]==r["reverse_fee_bps"]=="10" and int(r["yes_votes"])<10
        assert r["all_venues_permitted_by_pip"]==r["order_transaction_returned"]==r["executed"]=="False"
    assert sum(F(r["reverse_quote_usdc"])>=F("23.75") for r in rows)==6
    assert sum(r["veto"]=="True" for r in rows)==4
    assert sum(r["both_legs_using_scanned_pool"]=="True" for r in rows)==5
    # Two increasing counterexamples sharing exactly the Q6 point.
    a=lambda x:x*F(".9779002")
    b=lambda x:min(x,10**6)*F(".94")+max(0,x-10**6)*F(".979479375")
    assert a(25000000)==b(25000000)==24447505
    assert floor(a(P))>=ceil(F(".95")*P+FIX)>floor(b(P))
    cases=[(None,False,125155,125169),(6,False,125164,125178),
           (6,True,125171,125185),(9,False,125155,125169),(9,True,125162,125176)]
    for dec,mid,tie,win in cases:
        for goal,step in enumerate([tie,win]):
            assert settle(step-1,dec,mid)<T+goal<=settle(step,dec,mid)
    return rows,cases


def main():
    rows,cases=check()
    print("# Quote size and integer settlement\n")
    print("All seven public rows are 25 USDC requests from one 23 December 2026 sample "
          "start across three scan cycles. None tests 0.82 or 0.723662 USDC. All venue "
          "permission flags are false, all vote counts below ten and no executions recorded.\n")
    print("|ID|Cycle|Token atoms|Reverse USDC|Quoted gap %|Margin over 95% at 25 USDC|")
    print("|---|---:|---:|---:|---:|---:|")
    for r in rows:
        print(f'|{r["sample_id"]}|{r["scan_cycle"]}|{r["token_atomic_units"]}|'
              f'{r["reverse_quote_usdc"]}|{r["gap_pct"]}|{float(F(r["reverse_quote_usdc"])-F("23.75")):+.6f}|')
    print("\nMedian gap 2.824472%. Six clear the gross 95% arithmetic at 25. The two 10 bp fields "
          "do not show whether to deduct them again. One atom field cannot verify matching "
          "guaranteed buy credit and reverse debit. Separate minimums and clocks are missing.\n")
    print("Two hypothetical curves agree with Q6. One returns 97.79002% of input. Another "
          "returns 94% on the first unit and 97.9479375% on the rest. At 723,662 micros "
          "their outputs floor to 707,669 and 680,242, on opposite sides of the 693,608 "
          "required to retain 95% after a hypothetical 6,129 fixed cost.\n")
    print("## Separate reusable-account calculation\n")
    print("At par, 723,662 micro-USDC plus 6,129 fixed requires 729,791 to tie. "
          "Assuming 20 bp withheld on each leg, the continuous gross change is "
          "729791 / (723662 × 0.998²) − 1, about 1.251543525%. At exactly 1.25154%, "
          "729790.974593 before flooring falls one micro short. These cost assumptions "
          "are independent of the observed fee flags.\n")
    print("|Synthetic token decimals|Gross sale floored before fee|Net micros at +1.25154%|First tie|First gain|")
    print("|---|---|---:|---:|---:|")
    for dec,mid,tie,win in cases:
        print(f'|{dec or "Continuous"}|{"Yes" if mid else "No"}|{settle(125154,dec,mid)-T}|'
              f'{tie/100000:.5f}%|{win/100000:.5f}%|')
    print("\nAssume 1 USDC per token initially. If decimals are given the buy quantity "
          "rounds down to whole atoms. Final sale receipts always round down to whole "
          "micro-USDC. The change grid advances by 0.00001 percentage points. These "
          "thresholds cannot establish an executable return or venue eligibility. "
          "Run quote_size_check.py against outputs/Pip-Quote-Sample.csv.")


if __name__=="__main__":
    main()
