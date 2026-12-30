"""Post-failure data quality only. No price paths or selection."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import replay as r
from collections import Counter
from events import canon
OLD='e5c364f765dd11080314c1f65f95759ace841180a4a663a376f1039464b8ce3b'
def scan():
    r.ck(r.sha(r.encode(r.design()))==OLD)
    counts,exceptions,fields=Counter(),Counter(),Counter()
    for t,d in r.join(r.rows('o',counts),r.rows('d',counts),counts):
        if canon(t,d)!='kept':continue
        fields['kept']+=1
        try:q=r.prior.past.decomposition(t,d)
        except ValueError as e:
            r.ck(str(e) in ('route','total fees','LP balance','unknown side','structure'))
            exceptions[str(e)]+=1
            continue
        fees=(d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback)
        rates=(d.lp_fee_bps,d.protocol_fee_bps,d.creator_fee_bps,d.cashback_bps)
        gross=q['gross']
        if q['tag']=='exact_in':
            g,expected=r.m.pay(d.quote_amount_exact,rates)
            if g!=gross and expected==fees:
                exceptions['gross_only']+=1
                exceptions['gross_plus_one']+=g==gross+1
                exceptions['gross_minus_one']+=g+1==gross
                exceptions['gross_only_residue']+=q['off']==1
                exceptions['gross_only_routed']+=t.multi_hop
        else:
            expected=r.m.fraction(gross,rates)
            g=gross
        if g!=gross or fees!=expected:fields['formula']+=1
        elif q['off']:fields['remainder']+=1
        elif t.multi_hop:fields['multi']+=1
        elif not d.token_amount_exact or not gross:fields['zero']+=1
        else:fields['none']+=1
    return dict(method=r.sha(Path(__file__).read_bytes()),original=OLD,original_result='stopped during historical validation',events=counts,
                exceptions=exceptions,labels=fields)
if __name__=='__main__':
    result=scan()
    print(r.record(r.HERE/'Failure.json',r.encode(result)),result)
