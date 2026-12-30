"""Compare recorded approvals with the existing offline opening-cost calculation."""
from decimal import Decimal as D
from collections import Counter
import native as n
import morning as am
import opening_cost as model
from native import ok


def entry(row, vote):
    base = dict(time=am.local(vote['t']), token=vote['symbol'], yes=vote['yes'])
    missing = {'no_full_quote':'Incomplete quote', 'no_rate':'Missing rate', 'route_check':'Failed route'}
    if row['kind'] in missing:
        ok('data' not in row, 'unexpected prices')
        return dict(**base, reason=missing[row['kind']])
    ok(row['kind']=='included', 'unknown outcome')
    data=row['data']
    raw, ticket, bridge=data['raw'], data['ticket'], data['bridge']
    ok(type(raw) is int and type(ticket) is int and 420000<=raw<=820000
       and 420000<=ticket<=820000 and type(bridge) is bool,'bad amounts')
    rate=D(str(data['rate']))
    main, single=data['primary'],data['single']
    ok(single['rent'] in (model.STANDARD,model.EXTENDED)
       and main['rent']==single['rent']+int(bridge)*model.STANDARD
       and (bridge or main==single), 'inconsistent account count')
    labels={'blocked':'Below minimum','resize':'New price needed','fails':'Price failed','fits':'Fits model'}
    for cost in (main,single):
        floor=model.floor_raw(rate,cost['rent'])
        code=cost['status']
        ok(floor==cost['floor'] and code in labels and (ticket<floor)==(code=='blocked')
           and ((ticket>=floor and raw!=ticket)==(code=='resize')), 'cost outcome disagrees')
    # Keep the modeled principal and exit reserve. Remove only the buy fee to
    # check whether reducing that fee could possibly fix the opening margin.
    principal=D(ticket)/model.U
    mark=principal*min(rate,D(1))*D('.97')-model.FEE*model.LAM
    cost=principal*max(rate,D(1))+main['rent']*model.LAM
    short=mark<=cost*D('.85')
    ok(not short or main['status']=='blocked','inconsistent sensitivity')
    return dict(**base, reason=None, raw=raw, ticket=ticket, accounts=1+int(bridge),
                floor=main['floor'], primary=labels[main['status']], one=labels[single['status']],
                below_without_buy_fee=short)


def match(votes, rows, start, end):
    eligible=[v for v in votes if start<=v['t']<end and v['stage']=='market']
    index={(r['cycle'],r['hash']):r for r in rows}
    ok(len(index)==len(rows)==len(eligible), 'interval coverage')
    found=[]
    for v in sorted(eligible, key=lambda x:x['t']):
        key=(v['cycle'],v['digest'])
        ok(key in index, 'missing cost record')
        r=index.pop(key)
        ok(r['approved'] is v['approved'] and r['yes']==v['yes'], 'decision disagreement')
        if not v['approved']:
            continue
        ok(10<=v['yes']<=12 and not v['veto'] and not v['required'],'invalid approval')
        found.append(entry(r,v))
    ok(not index,'unmatched cost record')
    return found


def summary(votes, through, windows):
    rows=[]
    start=end=None
    for j,(lo,hi) in model.PERIODS.items():
        path=n.ROOT/f'opening-cost-{j}.json'
        if not path.exists():
            continue
        ok(through>=hi and (end is None or lo==end), 'partial approval coverage')
        if start is None:
            start=lo
        end=hi
        items=n.read(path)['rows']
        found=match(votes,items,lo,hi)
        w,=[w for w in windows if w['start']==n.iso(lo) and w['end']==n.iso(hi)]
        ok(sum(x['reason'] is None for x in found)==w['approved'],'approval count')
        rows.extend(found)
    if not rows:
        return None
    priced=[x for x in rows if x['reason'] is None]
    counts=Counter(x['one'] for x in priced)
    unsupported=sum(x['below_without_buy_fee'] for x in priced)
    sentence=(f"From {am.local(start)[:5]} to {am.local(end)[:5]} Israel time, the scanner approved "
              f"{len(rows)} {'review' if len(rows)==1 else 'reviews'}.")
    if len(priced)<len(rows):
        sentence+=f" Only {len(priced)} had enough information for a cost estimate."
    if priced:
        subject=('The purchase' if len(priced)==1 else 'Every purchase') if unsupported==len(priced) else f"{unsupported} of {len(priced)} purchases"
        sentence+=f" {subject} would start at or below the 15% stop if all required accounts were new, even with no network fee to buy."
    if priced and counts['New price needed']==len(priced):
        sentence+=" With only the token account new, the size check passed. Pip would still need a fresh price for the adjusted amount."
    return dict(rows=rows, summary=sentence)


def attach_receipts(display, votes, prices, cutoff, matches=None):
    """Link a vote to its own two minimum-receipt thresholds, including repeat tokens."""
    top=[v for v in votes if am.START<=v['t']<cutoff and v['stage']=='market' and v['yes']>=10]
    full=[q for q in prices if am.START<=q['t']<cutoff and q['cohort']=='full']
    lookup={(q['cycle'],q['hash'],q['t']):q for q in full}
    ok(len(lookup)==len(full) and len(top)==len(display),'review count mismatch')
    ok(matches is None or matches.keys()==lookup.keys(),'resale coverage')
    for vote,row in zip(top,display,strict=True):
        ok(row['time']==am.local(vote['t']) and row['token']==vote['symbol'] and
           row['passed'] is vote['approved'] and row['yes']==vote['yes'],'different price decision')
        if not vote['approved']:
            continue
        receipt=lookup.pop((vote['cycle'],vote['digest'],vote['t']),None)
        if receipt is None:
            continue
        amounts=receipt['cost']
        ok(-1<amounts['prior_hurdle']<=amounts['hurdle']<1,'invalid cost threshold')
        row.update(no_deposit=amounts['prior_hurdle'],all_deposits=amounts['hurdle'])
        if matches is not None:
            row['sale15'],row['sale60']=matches[vote['cycle'],vote['digest'],vote['t']]
            ok('Pending' not in (row['sale15'],row['sale60']),'price window still open')
    ok(not lookup,'unmatched approval')
