"""Daily peak-to-trough sensitivity for identical simulated trades."""
from decimal import Decimal as D, localcontext
from source import PRECISION, check, fmt, metadata
from replay import COSTS, START, strings

def extremes(points):
    # Measure both against their own prior peak. Percent and dollar extrema can differ.
    high = points[0]
    dollars = fraction = (D(0), high, high)
    for point in points:
        if point[2] > high[2]:
            high = point
        gap = high[2] - point[2]
        pct = gap * 100 / high[2]
        if gap > dollars[0]:
            dollars = gap, high, point
        if pct > fraction[0]:
            fraction = pct, high, point
    out = {'marks':len(points),'max_usd':dollars[0],'max_pct':fraction[0]}
    for unit,record in (('usd',dollars),('pct',fraction)):
        out[unit+'_peak'] = record[1]
        out[unit+'_low'] = record[2]
    return out

def path(a, months, cost):
    fixed, rate = COSTS[cost]
    first = months[0]['start']
    idx = {day.isoformat():i for i,day in enumerate(a.dates)}
    spy = a.prices['SPY']
    balance = START
    marks=[(first,'initial',START)]
    units = D(0)
    for m in months:
        left,right = idx[m['start']],idx[m['end']]
        check(marks[-1][0] == m['start'], 'Daily mark gap')
        if m['bought']:
            check(not units, 'Already invested')
            units = (balance-fixed)/(spy[left]*(1+rate))
            marks.append((m['start'],'entry',units*spy[left]*(1-rate)-fixed))
        check(bool(units)==m['active'], 'Unmatched exposure')
        for i in range(left+1,right+1):
            balance = units*spy[i]*(1-rate)-fixed if units else balance
            check(balance > 0,'Nonpositive liquidation estimate')
            marks.append((a.dates[i].isoformat(),'close',balance))
        if m['sold']:
            units=D(0)
        check(fmt(balance)==m['value'] and fmt(units)==m['units'],'Monthly mark changed')
    check(not units,'Unresolved sale')
    return {'with_entry':extremes(marks),'close_only':extremes([x for x in marks if x[1]!='entry'])}

def report(a, study):
    with localcontext() as ctx:
        ctx.prec=PRECISION
        paths=[]
        for k,s in study['summaries'].items():
            for method,summary in s.items():
                subset=[r for r in study['months'] if (r['cost'],r['strategy'])==(k,method)]
                p=path(a,subset,k)
                check(p['close_only']['marks'] + summary['all']['purchases'] == p['with_entry']['marks'],
                      'Entry count mismatch')
                for unit in ('max_usd','max_pct'):
                    check(p['with_entry'][unit]>=p['close_only'][unit],'Missing decline')
                check(p['with_entry']['max_usd']+D('0.000000000001')>=D(summary['all']['peak_to_trough_usd']),
                      'Monthly decline exceeds daily estimate')
                paths.append({'cost':k,'strategy':method,**p})
        return strings({**metadata(a),'paths':paths,'interpretation':[
            'Declines are positive magnitudes. They include the first cash balance.',
            'With entry adds the hypothetical round-trip net mark after each purchase.',
            'Close only values are session-end estimates. No intraday series is present.'
        ]})
