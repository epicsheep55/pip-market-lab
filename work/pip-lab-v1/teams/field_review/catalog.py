"""Check the reviewed PIP-236 receipt, including idle and incomplete trials."""
from collections import Counter
from common import ARMS, CLOCKS, FEE, PAIRS, check, eq, fixed, rounded, usd

COSTS=('gross','net20','net50')

def counts(v, toy):
    if v is None:
        return None
    s=v['screen']
    check(v['status'] in ('complete','unknown'),'catalog state')
    names={k:set(s['picks'][k]) for k in ARMS}
    check(all(len(names[k])==len(s['picks'][k])<=5 for k in ARMS),'distinct slots')
    check(s['raw']==sum(s['counts'].values()) and s['raw']>=s['distinct']>=0,'catalog count')
    if v['status']=='unknown':
        check(not any(names.values()),'unknown visit traded')
    else:
        check(len(names['liquid'])==len(names['core'])<=len(names['broad'])==
              min(5,s['counts'].get('eligible',0)),'filled rankings')
        if not toy:
            check(v['pages']==20 and s['raw']==2000 and not v['unsynced'] and
                  v['oldest_ms'] is not None and v['oldest_ms']<=600000,'complete coverage')
    return dict(status=v['status'],elapsed=v['source_ms'],attempted=v['attempted'],
        pages=v['pages'],maxAge=v['oldest_ms'],span=v['sync_span_ms'],unsynced=v['unsynced'],
        positions=s['raw'],identities=s['distinct'],eligible=s['counts'].get('eligible',0),
        filled={k:len(names[k]) for k in ARMS},overlap=len(names['core']&names['broad']))

def reconstruct(z,toy):
    eq(z['slots'],CLOCKS,'catalog times')
    check(z['independent_agreement'] is True and set(z['visits'])==set(CLOCKS)
          and set(z['pairs'])==set(PAIRS) and usd(z['cash_baseline'])==0,'catalog source')
    visits=[counts(z['visits'][t],toy) for t in CLOCKS]
    screens={}
    for arm in ARMS:
        summary=z['summary'][arm]
        series=[]
        matched=[]
        for i,name in enumerate(PAIRS):
            src=z['pairs'][name][arm]
            opening=visits[i] and visits[i]['status']=='complete'
            closing=visits[i+1] and visits[i+1]['status']=='complete'
            chosen=z['visits'][CLOCKS[i]]['screen']['picks'][arm] if opening else []
            eq([x['id'] for x in src['legs']],chosen,'ordered ticket identities')
            cover=Counter()
            values=[]
            for x in src['legs']:
                cover[x['status']]+=1
                check(x['status'] in (('matched','changed','missing') if closing else ('unknown',)),
                      'unavailable exit code')
                if x['status']=='matched':
                    for b in FEE:
                        fixed(usd(x['gross']),usd(x['net'+b]),1,b)
                    values.append(x)
                else:
                    check(all(x[k] is None for k in COSTS),'unmatched amount')
            matched.extend(values)
            slots=len(chosen)
            known=len(values)
            state=('unknown' if not opening or not closing else 'incomplete' if known!=slots else
                   'observed' if slots else 'idle')
            eq((src['slots'],src['priced'],src['state']),(slots,known,state),'arm state')
            p=dict(state=state,tickets=slots,known=known,coverage=dict(cover))
            for k in COSTS:
                p[k]=usd(src[k])
                if state in ('observed','idle'):
                    rounded(p[k],[usd(x[k]) for x in values],'per-period proceeds')
                else:
                    check(p[k] is None,'incomplete period published')
            if p['gross'] is not None:
                for b in FEE:
                    fixed(p['gross'],p['net'+b],slots,b)
            series.append(p)
        active=sum(x['state']=='observed' for x in series)
        known=sum(x['gross'] is not None for x in series)
        tickets=sum(x['tickets'] for x in series)
        distinct=len({x['id'] for x in matched})
        for field,expected in [('periods',11),('fully_priced_or_idle',known),('slots',tickets),
                ('matched',len(matched)),('missing',tickets-len(matched)),('distinct_matched',distinct)]:
            eq(summary[field],expected,'catalog '+field)
        for k in COSTS:
            calendar=usd(summary['complete_sequence'][k])
            subtotal=usd(summary['matched_only'][k])
            less=usd(summary['matched_without_best_id'][k])
            if known==11:
                rounded(calendar,[x[k] for x in series],'full period sum')
            else:
                check(calendar is None,'incomplete calendar published')
            if matched:
                rounded(subtotal,[usd(x[k]) for x in matched],'all observed lots')
                remove=summary['contributors'][0]['id'] if summary['contributors'] else None
                rounded(less,[usd(x[k]) for x in matched if x['id']!=remove],'remove top at 20bp')
            else:
                check(subtotal is None and less is None,'missing observations published')
        screens[arm]=dict(series=series,n=known,matched=len(matched),slots=tickets,distinct=distinct,
            active=active,total={b:usd(summary['complete_sequence']['net'+b]) for b in FEE},
            known={b:usd(summary['matched_only']['net'+b]) for b in FEE},
            without={b:usd(summary['matched_without_best_id']['net'+b]) for b in FEE})
    for alt in ('core','liquid'):
        shared=[(w,a) for w,a in zip(screens['broad']['series'],screens[alt]['series'])
                if w['gross'] is not None and a['gross'] is not None]
        rec=z['paired']['broad_minus_'+alt]
        eq((rec['pairs'],rec['excluded']),(len(shared),11-len(shared)),'paired exclusions')
        gaps={}
        for b in FEE:
            key='net'+b
            amount=usd(rec['difference'][key])
            better=rec['more_after_'+b]
            if shared:
                terms=[value for w,a in shared for value in (w[key],-a[key])]
                rounded(amount,terms,'shared-period difference')
            else:
                check(amount is None,'no common periods')
            # Rounded equal totals cannot resolve sub-micro wins.
            definite=sum(w[key]>a[key] for w,a in shared)
            possible=sum(w[key]>=a[key] for w,a in shared)
            check(definite<=better<=possible,'ranking win count')
            gaps[b]=dict(amount=amount,better=better)
        screens[alt].update(count=len(shared),diff=gaps)
    return dict(visits=visits,halt=bool(z['halt']),screens=screens)

