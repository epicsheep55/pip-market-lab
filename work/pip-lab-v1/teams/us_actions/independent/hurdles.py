"""Algebra only on hypothetical dollars. No prices, API, market returns or orders."""
from fractions import Fraction as F
from decimal import Decimal,localcontext
from hashlib import sha256
from pathlib import Path
import sys
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from sessions import encode,write_or_check,check
def show(x):
    with localcontext()as ctx:
        ctx.prec=46
        return f"{Decimal(x.numerator)/Decimal(x.denominator):.10f}"
def exact(x):
    return {'ratio':str(x),'decimal':show(x)}
def bound(bp):
    f=F(bp,10000)
    b=1+f
    s=1-f
    out={}
    for weight in (10,80,100):
        budget=F(8*weight,100)
        if budget<=1:
            out[weight]=dict(budget=show(budget),max_cents=None,reason="charge exceeds allocation")
            continue
        p=(budget-1)/b
        z=int(100*p)
        entry=F(z,100)*b+1
        check(entry<=budget<entry+b/100,'whole cent')
        gap=entry-(F(z,100)*s-1)
        needed=(entry+1)/s
        n=(100*needed).__ceil__()
        check(F(n-1,100)*s-1<entry<=F(n,100)*s-1,'required cent')
        out[weight]=dict(budget=show(budget),max_cents=z,entry_debit=show(entry),
                         cash_left=show(budget-entry),max_unrounded=exact(p),
                         unchanged_loss_one_share=exact(gap),
                         one_share_break_even_cents=n,one_share_break_even_pct=exact((needed*100/z-1)*100))
    # Each notional just exhausts its assigned sleeve after entry costs.
    notionals=((32000-1)/b,(4000-1)/b,(4000-1)/b)
    start=sum(notionals)*b+3
    value=lambda core,grow: (notionals[0]*(1+core)+sum(notionals[1:])*(1+grow))*s-3
    check(start==40000,'start')
    loss=start-value(0,0)
    check(loss==6+2*f*(40000-3)/b,'flat loss')
    grow_even=loss/(sum(notionals[1:])*s)
    grow_month=(4000+loss)/(sum(notionals[1:])*s)
    all_even=loss/(sum(notionals)*s)
    all_month=(4000+loss)/(sum(notionals)*s)
    check(value(0,grow_even)==start and value(all_even,all_even)==start,'break even')
    check(value(0,grow_month)==start+4000 and value(all_month,all_month)==start+4000,'target')
    check(grow_month==F((44003*(10000+bp)-39997*(10000-bp)),7998*(10000-bp)),'identity')
    return dict(cent_price_caps=out,undivided_initial_capital=40000,entry_notionals=list(map(exact,notionals)),
                unchanged_round_trip_loss=exact(loss),unchanged_liquidation=exact(value(0,0)),
                equal_growth_only_break_even_pct=exact(100*grow_even),equal_growth_only_4000_pct=exact(100*grow_month),
                equal_all_break_even_pct=exact(100*all_even),equal_all_4000_pct=exact(100*all_month))
def main():
    results={str(bp):bound(bp)for bp in (5,20)}
    proof=dict(method=sha256(Path(__file__).read_bytes()).hexdigest(),illustrative_bounds_only=True,results=results)
    print(write_or_check("Bounds.json",encode(proof)))
    for bp,r in results.items():
        print(bp,{k:(q['max_cents'],q.get('one_share_break_even_cents'),q.get('unchanged_loss_one_share',{}).get('decimal'))for k,q in r['cent_price_caps'].items()})
        print({k:v['decimal']for k,v in r.items()if type(v)is dict and 'decimal'in v})
if __name__=='__main__':
    check(sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and sys.flags.isolated and sys.flags.no_site,'runtime')
    main()
