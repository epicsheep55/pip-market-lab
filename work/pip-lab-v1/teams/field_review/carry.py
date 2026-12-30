"""Audit the PIP-286 ledger without re-reading market snapshots."""
from fractions import Fraction
from common import ARMS, CLOCKS, FEE, U, check, eq, rounded, same, usd

BOOKS=('carry','reset','hold','reserve','matched')

def audit_book(history,book,targets,method,b):
    prior={}
    initial=600*U if method in ('reserve','matched') else 0
    cash=3100*U-initial
    reserve=initial
    fees=[]
    units=[]
    purchases=sales=0
    check(1<=len(history)<=12,'ledger length')
    for i,step in enumerate(history):
        eq(step['slot'],CLOCKS[i],'ledger slot')
        if 'failure' in step:
            check(i+1==len(history) and book['net'] is None and book['end'] is None,
                  'withheld ledger')
            eq((book['slot'],book['state']),(step['slot'],step['failure']),'invalidated slot')
            check(book['state'] in ('missing','changed','unknown') or
                  (book['state']=='shortfall' and method=='matched'),'failure type')
            return dict(state=book['state'],slot=book['slot'],net=None),units
        target=set() if i==11 else set(targets[0 if method=='hold' else i])
        old=set(prior)
        renew=old & target if method in ('reset','matched') else set()
        eq(set(step['renewed']),renew,'renewals')
        eq(set(step['retained_without_sale']),(old & target)-renew,'unchanged units')
        eq({q['id'] for q in step['sold']},old-target|renew,'sold target')
        eq({q['id'] for q in step['bought']},target-old|renew,'bought target')
        flows=[cash]
        for leg in step['sold']:
            q=prior.pop(leg['id'])
            eq((leg['units'],leg['opened']),q,'units sold')
            amount=usd(leg['credit'])
            fee=usd(leg['charge'])
            same(Fraction(amount*int(b),10_000-int(b)),fee,'sale fees')
            fees.append(fee)
            flows.append(amount)
            sales+=1
        extra=usd(step['extra_charges'])
        check(extra>=0 and (method=='matched' or extra==0),'extra fee source')
        remaining=usd(step['reserve'])
        same(reserve-extra,remaining,'reserve funding')
        reserve=remaining
        flows.append(extra)
        for leg in step['bought']:
            check(leg['id'] not in prior and Fraction(leg['units'])>0,'quantity bought')
            prior[leg['id']]=(leg['units'],step['slot'])
            debit=usd(leg['all_in'])
            fee=usd(leg['charge'])
            same(Fraction(debit*int(b),10_000+int(b)),fee,'purchase fees')
            flows.append(-debit)
            fees.append(fee)
            purchases+=1
        eq(set(prior),target,'target positions')
        units.append({k:q[0] for k,q in prior.items()})
        cash=usd(step['idle_cash'])
        check(cash>=0 and reserve>=0,'negative funding')
        rounded(cash,flows,'settlement')
        rounded(usd(step['marked_total']),[cash,reserve,usd(step['held_reference_value'])],'valuation')
    check(len(history)==12 and book['state']=='complete' and not prior,'full liquidation')
    eq((purchases,sales),(book['buys'],book['sales']),'trade count')
    check(sales==purchases,'open lot')
    end=usd(book['end'])
    net=usd(book['net'])
    charges=usd(book['charges'])
    turnover=usd(book['turnover'])
    rounded(end,[cash,reserve],'free cash')
    eq(end-3100*U,net,'net cash')
    same(usd(book['gross'])-charges,net,'gross less fees')
    rounded(net,[usd(v) for v in book['by_id'].values()],'net by asset')
    rounded(charges,fees,'total costs')
    same(Fraction(turnover*int(b),10000),charges,'turnover')
    return dict(state='complete',net=net,fees=charges,buys=purchases,sales=sales),units

def reconstruct(source,catalog):
    out={}
    for arm in ARMS:
        visits=[catalog['visits'][s] for s in CLOCKS[:-1]]
        targets=[v['screen']['picks'][arm] if v and v['status']=='complete' else None for v in visits]
        repeat=sum(len(set(x)&set(y)) for x,y in zip(targets,targets[1:]) if x is not None and y is not None)
        sets=len({frozenset(x) for x in targets if x is not None})
        info=source['coverage'][arm]
        eq((repeat,sets),(info['repeated_cells'],info['distinct_sets']),'coverage of renewals')
        eq([p['targets'] for p in info['legs']],targets,'mandate source')
        for b in FEE:
            books=source['summary'][arm][b]
            effects=source['effects'][arm][b]
            ledgers=source['ledgers'][arm][b]
            measures={}
            quantities={}
            for m in BOOKS:
                measures[m],quantities[m]=audit_book(ledgers[m],books[m],targets,m,b)
            for x,y in zip(quantities['reserve'],quantities['matched']):
                eq(x,y,'smaller matched holdings')
            delta=usd(effects['net_advantage'])
            charge_effect=usd(effects['matched_control']['difference'])
            for left,right,gap in [('carry','reset',delta),('reserve','matched',charge_effect)]:
                x,y=measures[left]['net'],measures[right]['net']
                if None in (x,y):
                    check(gap is None,'missing turnover comparison')
                else:
                    same(x-y,gap,'account difference')
            if charge_effect is not None:
                check(charge_effect>=0 and charge_effect==usd(effects['matched_control']['extra_charges']),
                      'identical quantity fees')
                same(measures['matched']['fees']-measures['reserve']['fees'],charge_effect,'net extra fees')
            check((delta is None)==(catalog['summary'][arm]['complete_sequence']['net'+b] is None),
                  'investment coverage')
            outcome=effects['verdict']
            if delta is None:
                check(outcome=='unknown','withdraw comparison')
            else:
                eq(measures['reset']['sales']-measures['carry']['sales'],repeat,'avoided exchanges')
                saving=usd(effects['turnover_saved'])
                same(usd(books['reset']['turnover'])-usd(books['carry']['turnover']),saving,'turnover reduction')
                same(usd(effects['charges_saved'])+usd(effects['gross_difference']),delta,'fee decomposition')
                if not repeat:
                    eq(outcome,'uninformative','no repeat')
                elif delta and saving: # A rounded zero cannot decide the exact sign.
                    eq(outcome,'advantage' if delta>0 and saving>0 else 'no advantage','carry decision')
            out[arm+'_'+b]=dict(**measures,delta=delta,matched_delta=charge_effect,sets=sets,
                                  renewals=repeat,outcome=outcome)
    return out

