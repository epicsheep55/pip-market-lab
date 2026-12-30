"""Post-seal discrepancy check for distinct fee and gross-base failures. No repricing."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import json
from replica import (Counter,START,HERE,SOL,check,keep,sha,model,previous,grade,read,join,seal)


def classify(t,d):
    exact = t.side=='buy' and d.instruction in ('buy_exact_quote_in','buy_exact_quote_in_v2','multi_hop_swap')
    observed = (d.lp_fee,d.protocol_fee,d.creator_fee,d.cashback)
    rates = model.vector(d)
    gross = d.user_quote_amount if exact else d.quote_amount_exact
    if exact:
        q,expected,g = model.exact_spend(d.quote_amount_exact,rates)
        residue = d.quote_amount_exact-gross-sum(observed)
    else:
        expected = model.charges(gross,rates)
        residue = (d.user_quote_amount-gross)-(1 if t.side=='buy' else -1)*sum(observed)
        g = q = gross
    anomalous = exact and expected==observed and g!=gross
    status = ('formula' if expected!=observed or g!=gross else 'remainder' if residue else 'multi'
              if t.multi_hop else 'zero' if min(gross,d.token_amount_exact)<=0 else 'none')
    return status,anomalous,dict(recorded_minus_G=gross-g,provisional_minus_G=q-g,
                                  residue=residue,route=t.multi_hop,matched_fees=observed==expected,
                                  flagged_by_frozen=grade(t,d),instruction=d.instruction)


def run():
    pinned = seal()
    original = HERE/'reconstruction.json'
    check(sha(original)=='b886386b982285fdf7c17d9f579c3687a3d530f4c2e828c9b90634834c498f80','original')
    data = json.loads(original.read_bytes())['details']
    reads = Counter()
    selected,bad_pools,seen = set(),set(),set()
    previous_bad = {}
    counts,strict,cross = Counter(),Counter(),Counter()
    exceptions = Counter()
    affected = Counter()
    for t,d in join(read('o'),read('d'),reads):
        if not previous.eligible(t,d,SOL):
            continue
        age = t.ts-START
        if age<300:
            selected.add(t.pool)
        tag,unmatched,diag=classify(t,d)
        frozen = diag['flagged_by_frozen']
        strict[tag]+=1
        counts[frozen]+=1
        if tag!=frozen:
            cross[frozen+' to '+tag]+=1
        if unmatched:
            exceptions[tuple(diag.items())]+=1
            bad_pools.add(t.pool)
            check(frozen!='none','unrecognized mismatch')
            when = ('selection' if age<300 else 'entry' if 305<=age<365 else
                    'sale' if 1205<=age<1265 else 'outside')
            affected['observed_'+when]+=1
        if t.pool in selected:
            anchor = 'entry' if 305<=age<365 else 'sale' if 1205<=age<1265 else ''
            if anchor and (t.pool,anchor) not in seen:
                seen.add((t.pool,anchor))
                affected[anchor+'_current']+=unmatched
                affected[anchor+'_prior']+=bool(previous_bad.get(t.pool))
        previous_bad[t.pool]=unmatched
    check(dict(reads)==data['coverage'] and dict(counts)==data['summary']['all_labels'],'repeated input')
    check(previous.peak_bytes()<650000000,'memory')
    return dict(seal=pinned,original=sha(original),script=sha(HERE/'diagnose.py'),original_labels=dict(counts),
                formula_first_labels=dict(strict),label_differences=dict(cross),fees_match_gross_diff=sum(exceptions.values()),
                affected_pools=len(bad_pools),selected_affected_pools=len(selected & bad_pools),
                timing_and_use=dict(affected),exceptions=[dict(rows=n,**dict(k)) for k,n in exceptions.items()])


if __name__=='__main__':
    print(keep(HERE/'diagnostic.json',run(),True))
