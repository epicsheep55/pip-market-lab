"""PIP-290 independent reproduction from the sealed per-period aggregate receipt."""
from common import CLOCKS, PAIRS, FEE, check, eq, fixed, rounded, same, usd

CASES=('core','matched','broad')
METHODS=('ranked','uniform','forced','cash')
COMPLETE=('observed','idle')

def reconstruct(obj,catalog):
    src=obj['evidence']
    check(src['independent_agreement'] is True and src['pairs']==11,'ceiling witness')
    eq([p['pair'] for p in src['periods']],PAIRS,'ceiling dates')
    shared=[]
    excluded=[]
    for i,p in enumerate(src['periods']):
        key=p['pair']
        legs=p['cases']
        for label,t in [('opening',CLOCKS[i]),('closing',CLOCKS[i+1])]:
            record=catalog['visits'][t]
            eq(p[label],bool(record and record['status']=='complete'),'ceiling visit')
        for case in CASES:
            leg=legs[case]
            n=leg['chosen']
            if p['opening']:
                eq(n,catalog['pairs'][key]['core' if case=='matched' else case]['slots'],'matched count')
                check(leg['eligible']>=n and sum(leg['outcomes'].values())==leg['eligible'],'eligible exits')
                if case!='core':
                    eq(leg['eligible'],catalog['visits'][CLOCKS[i]]['screen']['counts'].get('eligible',0),
                       'eligible universe')
            else:
                check(n is None,'unknown slot count')
            expected=('unknown' if not (p['opening'] and p['closing']) else
                      'incomplete' if leg['eligible_priced']<leg['eligible'] else
                      'observed' if n else 'idle')
            eq(leg['state'],expected,'eligible exit coverage')
            for b in FEE:
                row=leg['fees'][b]
                if case!='matched':
                    eq(row['ranked'],catalog['pairs'][key][case]['net'+b],'ranked source')
                if expected in COMPLETE:
                    v={m:usd(row[m]) for m in METHODS}
                    check(v['forced']>=max(v['ranked'],v['uniform']) and
                          v['cash']>=max(0,v['forced']),'best fixed-count outcomes')
                    eq(row['forced_choices']['held'],n,'forced basket')
                    if not n:
                        check(set(v.values())=={0},'idle ceiling')
                else:
                    check(all(row[m] is None for m in METHODS[1:]),'unobserved perfect ranking')
        if all(x['state'] in COMPLETE for x in legs.values()):
            shared.append(legs)
            for b in FEE:
                check(usd(legs['matched']['fees'][b]['forced'])>=usd(legs['core']['fees'][b]['forced']),
                      'perfect ranking on nested lists')
        else:
            excluded.append(key)
    eq(excluded,src['excluded'],'ceiling omissions')
    eq(len(shared),src['complete_pairs'],'ceiling count')
    eq(src['full_calendar'],src['common_complete'] if len(shared)==11 else None,'full calendar gate')
    out={}
    for b in FEE:
        source=src['common_complete'][b]
        if not shared:
            check(source is None,'empty ceiling totals')
            out[b]=None
            continue
        active=sum(frame['core']['chosen']>0 for frame in shared)
        eq((len(shared),active),(source['pairs'],source['active_pairs']),'ceiling shared trials')
        amounts={}
        for case in CASES:
            for method in METHODS:
                basis=source['outcomes'][case][method]
                expected_tickets=sum(x[case]['fees'][b]['cash_choices']['held'] if method=='cash'
                                     else x[case]['chosen'] for x in shared)
                eq(expected_tickets,basis['tickets'],'ceiling tickets')
                net=usd(basis['net'])
                fixed(usd(basis['gross']),net,expected_tickets,b)
                rounded(net,[usd(x[case]['fees'][b][method]) for x in shared],'ceiling shared sum')
                amounts[case,method]=net
        for method in METHODS:
            core,matched,broad=[amounts[k,method] for k in CASES]
            metrics=source['breadth'][method]
            same(matched-core,usd(metrics['same_count']),'same-count difference')
            same(broad-matched,usd(metrics['extra_slots']),'extra exposures')
            same(broad-core,usd(metrics['overall']),'wide minus narrow')
        ideal=usd(source['breadth']['forced']['same_count'])
        check(ideal>=0,'negative nested hindsight')
        if not active:
            check(ideal==0 and source['positive_forced_room'] is None,'no active trial')
        out[b]=dict(**{k:amounts[k,'ranked'] for k in CASES},
                    uniform=amounts['matched','uniform'],count=len(shared),active=active,
                    diff=usd(source['breadth']['ranked']['same_count']),perfect=ideal,
                    tickets=source['outcomes']['matched']['ranked']['tickets'],
                    wider=usd(source['breadth']['ranked']['extra_slots']))
    return out

