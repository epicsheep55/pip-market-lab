"""PIP-365. Compare each original choice with a same-hour mean of eligible others."""
from collections import Counter
from decimal import Decimal, localcontext
from fractions import Fraction as Q
from statistics import median

NAMES=('BNB','BTC','ETH','SOL','TAO','XRP','ZEC')
VALUES=('pick_net','peer_net','gap','pick_gross','peer_gross','pick_cost','peer_cost')


def mean(values):
    rows=list(values)
    return sum(rows,Q(0))/len(rows) if rows else None


def display(x):
    if x is None:
        return ''
    if isinstance(x,Q):
        with localcontext() as ctx:
            ctx.prec=60
            return format(Decimal(x.numerator)/Decimal(x.denominator),'.15f')
    return x


def choice(chosen, offers):
    """Use all seven terms. A refusal is observed, a missing required price is unknown."""
    assert set(offers)<=set(NAMES)
    if not chosen:
        return dict(symbol='',category='blank')
    assert chosen in NAMES
    states={s:offers[s]['status'] if s in offers else 'missing' for s in NAMES}
    assert set(states.values())<={'ok','close','open','missing','unresolved'}
    count=Counter(states.values())
    complete=not (count['missing']+count['unresolved'])
    nominee=states[chosen]
    picked=nominee=='ok'
    others=[s for s in NAMES if s!=chosen and states[s]=='ok']
    d=dict(symbol=chosen,status=nominee,missing=count['missing'],unresolved=count['unresolved'],
           close=count['close'],open=count['open'],known_ok=count['ok'],
           peers=len(others) if complete else None,peer_symbols=' '.join(others) if complete else '',
           category='missing' if not complete else 'matched' if picked and others else
                    'sole' if picked else 'refused' if others else 'none')
    d.update(dict.fromkeys(VALUES))
    if not complete:
        return d
    for field in ('net','gross'):
        if picked:
            d['pick_'+field]=Q(offers[chosen][field])
        if others:
            d['peer_'+field]=mean(Q(offers[s][field]) for s in others)
    for side in ('pick','peer'):
        if d[side+'_net'] is not None:
            cost=d[side+'_gross']-d[side+'_net']
            assert cost>=0
            d[side+'_cost']=cost
    if d['category']=='matched':
        d['gap']=d['pick_net']-d['peer_net']
    return d


def summarize(events):
    records=[r for r in events if r['category']!='blank']
    categories=Counter(r['category'] for r in records)
    statuses=Counter(r['status'] for r in records)
    pairs=[r for r in records if r['category']=='matched']
    complete=not categories['missing']
    result=dict(nominations=len(records),eligible=statuses['ok'],refused_close=statuses['close'],
                refused_open=statuses['open'],missing_pick=statuses['missing']+statuses['unresolved'],
                missing_peer=sum(r['missing']+r['unresolved'] for r in records)-statuses['missing']-statuses['unresolved'],
                incomplete=categories['missing'],no_eligible=categories['none'],failed_with_peers=categories['refused'],
                sole=categories['sole'],matched=len(pairs),peer_orders=sum(t['peers'] for t in pairs))
    assert len(records)==sum(result[f] for f in ('matched','sole','failed_with_peers','no_eligible','incomplete'))
    assert len(records)==sum(result[f] for f in ('eligible','refused_close','refused_open','missing_pick'))
    for label,field in [('vs_peer','gap'),('vs_cash','pick_net'),('peers_vs_cash','peer_net')]:
        signs=Counter((r[field]>0)-(r[field]<0) for r in pairs)
        for word,value in [('ahead',1),('tie',0),('behind',-1)]:
            result[label+'_'+word]=signs[value] if complete else None
    for f in VALUES:
        result[f]=mean(r[f] for r in pairs) if complete else None
    result['median_gap']=median(r['gap'] for r in pairs) if complete and pairs else None
    if complete and pairs:
        assert result['gap']==result['pick_net']-result['peer_net']
        for side in ('pick','peer'):
            assert result[side+'_gross']-result[side+'_net']==result[side+'_cost']
    return result
