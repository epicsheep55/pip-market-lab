"""Render both price comparisons from the frozen fractions."""
import csv,io
from decimal import Decimal,localcontext,ROUND_HALF_EVEN
from datetime import datetime,timezone
from fractions import Fraction as Q
import measure as m
def utc(t):
    return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec='milliseconds').replace('+00:00','Z')
def number(x):
    if x is None:return ''
    q=Q(x)
    with localcontext() as c:
        c.prec=90
        return format((Decimal(q.numerator)/q.denominator).quantize(Decimal('.00000001'),rounding=ROUND_HALF_EVEN),'f')
def csvfile(rows):
    stream=io.StringIO(newline='')
    dr=csv.writer(stream,lineterminator='\n')
    for r in rows:
        m.need(len(r)==len(rows[0]))
        for a in r:
            if type(a)is str:m.need(not a.startswith(('=','+','@','\n','\t','\r')))
        dr.writerow(r)
    return stream.getvalue().encode('utf8')
def write_tables(b,ends,stats):
    links=stats['links'];reversed_pairs={v:k for k,v in links.items()}
    data=[['sample','symbol','team','quote','original_minimum','original_time_utc','original_bid','original_ask',
        'second_time_utc','second_bid','second_ask','last_time_utc','last_bid','last_ask','previous_midpoint_change_pct',
        'pairing','partner','first_day_net_pct','new_entry_net_pct','hold_both_days_net_pct','difference_pp']]
    for name in m.KEYS:
        for r in b[name]['rows']:
            s=r['symbol'];z=ends[name].get(s)
            a=r['previous'];q=r['start'];partner='';group='earlier eight'
            if name=='screen':
                group=('matched gainer'if s in links else 'matched peer'if s in reversed_pairs
                       else 'unmatched gainer'if m.high(r)else 'unused peer')
                partner=links.get(s,reversed_pairs.get(s,''))
            first=m.result(a,q)
            rec=[name,s,r['team'],r['quote'],r['minimum'],utc(a['at']),a['bid'],a['ask'],utc(q['at']),q['bid'],q['ask']]
            rec+=[utc(z['at']),z['bid'],z['ask']]if z else ['','','']
            rec+=[number(m.movement(r))if name=='screen'else '',group,partner,number(first)]
            rec+=[number(m.result(q,z))if z else '']
            if z and name=='pilot':
                hold=m.result(a,z)
                rec.extend([number(hold),number(hold-first)])
            else:rec.extend(['',''])
            data.append(rec)
    for_matched=[['team','leader','peer','leader_move_pct','peer_move_pct','leader_spread_bps','peer_spread_bps',
                 'priced_together','leader_new_net_pct','peer_new_net_pct','leader_minus_peer_pp']]
    m0={x['symbol']:x for x in b['screen']['rows']}
    for a,k in sorted(links.items()):
        left=m0[a];right=m0[k]
        fixed=[left['team'],a,k,number(m.movement(left)),number(m.movement(right)),
               number(m.spread(left['start'])*10000),number(m.spread(right['start'])*10000)]
        if a in ends['screen']and k in ends['screen']:
            u=m.result(left['start'],ends['screen'][a]);v=m.result(right['start'],ends['screen'][k])
            fixed+=['yes',number(u),number(v),number(u-v)]
        else:fixed+=['no','','','']
        for_matched.append(fixed)
    return {'Markets.csv':csvfile(data),'Matched.csv':csvfile(for_matched)}
