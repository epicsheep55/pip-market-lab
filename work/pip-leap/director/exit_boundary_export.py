"""Create an exact, wallet-free comparison for the explanation of stage prices.
Only the frozen illustration amounts and public prices for closed period A.
"""
import hashlib,json
from math import floor,ceil
from fractions import Fraction as F
from exit_levels import bounds,verify,universal,aggregate,BASE,FEE,RENT
from exit_independent import D

def row(p,d,stress):
    ratios=bounds(p,d,stress)
    a=p*BASE*(F(99,100) if stress else 1)
    b=p+FEE+RENT*d
    def at_price(r):
        amount=a*r
        return {
           "legacy_stop":floor(amount)-FEE<=F(17,20)*b,
           "mark_stop":p*r<=F(17,20)*b,
           "mark_first":p*r>=F(6,5)*b,
           "first_sale_net_clear":floor(amount/2)-FEE>=F(3,5)*b,
           "second_sale_net_clear":floor(amount/4)-FEE>=F(7,20)*b,
           "single_terminal_money":floor(amount)-FEE-b
        }
    minimums={"legacy_safe":floor(F(17,20)*b+FEE)+1,
              "first_sale":ceil(F(3,5)*b+FEE),
              "second_sale":ceil(F(7,20)*b+FEE),
              "positive_final":floor(b+FEE)+1}
    cases={str(r):at_price(r) for r in [F(1),F('1.20'),F('1.40'),F('1.411')]}
    first=ratios["sale_tp1"]
    second=ratios["sale_tp2"]
    assert at_price(first)["first_sale_net_clear"] and at_price(first)["mark_first"]
    assert at_price(second)["second_sale_net_clear"] and second*p>=F(7,5)*b
    assert at_price(ratios["cash_positive"])["single_terminal_money"]>0
    assert not at_price(ratios["first_safe"])["legacy_stop"]
    assert floor(a*first/2)==minimums['first_sale'] and floor(a*second/4)==minimums['second_sale']
    assert floor(a*ratios['cash_positive'])==minimums['positive_final']
    assert floor(a*ratios['first_safe'])==minimums['legacy_safe']
    gains={k:100*(r-1) for k,r in ratios.items() if k!="unchanged_margin"}
    pct_display={k:str(ceil(r*10**6) if k!='mark_cut' else floor(r*10**6)) for k,r in gains.items()}
    return {"principal":p,"lock_lamports":d,"stress":stress,
            "deposit":RENT*d,"basis":b,"maximum_principal":floor(820000-FEE-RENT*d),
            "whole_gross_thresholds":minimums,"ratio":{k:v for k,v in ratios.items() if k!="unchanged_margin"},
            "unchanged_margin":ratios["unchanged_margin"],"probes":cases,
            "boundary_micro_percent":pct_display}

def proof():
    frontiers=[]
    for d in [0,767350,1521825]:
        for stress in [False,True]:
            current=universal(d,stress)
            low=current['forced_through']
            unsure=current['ambiguous']
            ranges=[]
            if low>=420000:
                ranges.append([420000,low,True])
            for p,trigger in unsure:
                if p<420000:continue
                if ranges and ranges[-1][2]==trigger:
                    ranges[-1][1]=p
                else:ranges.append([p,p,trigger])
            if current['safe_from'] is not None:
                begin=max(current['safe_from'],420000)
                if ranges and ranges[-1][2]==False:ranges[-1][1]=current['cap']
                elif begin<=current['cap']:ranges.append([begin,current['cap'],False])
            assert ranges[0][0]==420000 and ranges[-1][1]==current['cap']
            assert all(a[1]+1==b[0] for a,b in zip(ranges,ranges[1:]))
            # Exhaustive integer cross-multiplication is independent of the envelope proof.
            numer,denom=(BASE*(F(99,100) if stress else 1)).as_integer_ratio()
            # convert charge to 1/100000 micro and clear the 20 denominator of 85%
            fee=306450000
            fixed=fee+6129*d
            for left,right,trigger in ranges:
                assert all(((p*numer//denom*100000-fee)*20 <= 17*(p*100000+fixed))==trigger for p in range(left,right+1))
            frontiers.append({"lock_lamports":d,"stress":stress,"bands":ranges,
                              "cases":sum(b-a+1 for a,b,t in ranges)})
    return frontiers

def build():
    examples=[row(p,l,h) for p in (420000,620000,723662) for l in (0,767350,1521825) for h in (False,True)]
    audit=proof()
    reference=json.loads((D/'Exit-ratio-reference.json').read_bytes())
    for line,expected in zip(examples,reference,strict=True):
        assert expected["label"]==[line["principal"],line["lock_lamports"],line["stress"],line["probes"]["1"]["legacy_stop"]]
        assert expected['gross']==[line["whole_gross_thresholds"][k] for k in ('legacy_safe','positive_final','first_sale','second_sale')]
        assert [F(k) for k in expected['cuts']]==[line['ratio'][k] for k in ('first_safe','cash_positive','sale_tp1','sale_tp2')]
    assert [[s['lock_lamports'],s['stress'],s['cases'],s['bands']] for s in audit]==json.loads("[[0,false,396936,[[420000,816935,false]]],[0,true,396936,[[420000,816935,false]]],[767350,false,349905,[[420000,769904,false]]],[767350,true,349905,[[420000,421277,true],[421278,769904,false]]],[1521825,false,303663,[[420000,719727,true],[719728,719731,false],[719732,719733,true],[719734,723662,false]]],[1521825,true,303663,[[420000,723662,true]]]]")
    packet={"scenario":"Entry and exit 50000 lamports each at 61.29 USD per SOL, no deposit release, USDC at par. Ideal quarters only.",
        "units":"Money in micro-USDC. Price ratios printed as exact rational strings. boundary_micro_percent is a conservative six-decimal percent times 1000000, upward except inclusive mark stop. Use exact ratios for tests.",
        "bands_format":"Inclusive first micro, last micro, old 85 percent stop at flat price. A false flag alone is not tradability.",
        "base_factor":BASE,"network_each":FEE,"boundary_checks":verify(),"integer_check_count":sum(u['cases'] for u in audit),
        "threshold_examples":examples,"integer_eligibility":audit,"public_A":aggregate()}
    return packet

if __name__=='__main__':
    doc=build()
    target=D/'Exit-boundaries.json'
    blob=(json.dumps(doc,sort_keys=True,indent=2,default=str)+'\n').encode()
    if target.exists():assert target.read_bytes()==blob
    else:
        with target.open('xb') as out:out.write(blob)
    print(target,hashlib.sha256(blob).hexdigest(),len(blob))
    print(doc['boundary_checks'],doc['integer_check_count'])
    print(doc['integer_eligibility'])
