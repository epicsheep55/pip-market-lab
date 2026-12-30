"""Study-only price checks. Never infer cash proceeds or a trade from a price."""
from collections import Counter
from datetime import datetime, timezone
from math import isfinite
from statistics import median
import csv
import io
import json
import re

def real(x):
    return type(x) in (float,int) and isfinite(x)


def first_recent(points,seconds,end):
    for p in points:
        if p['group']!='first':continue
        lo=p['at']+seconds
        if end<lo+60:
            yield p,'pending',None
            continue
        mark=p['horizons'].get(str(seconds),{})
        amt=mark.get('move')
        if not real(amt) or not -100<=amt<=1e40 or not lo<=mark.get('observed',0)<=mark.get('received',0)<lo+60:
            yield p,'unknown',None
            continue
        yield p,'extreme' if amt>=900 or amt<=-90 else 'observed',amt


def sensitivity(d):
    """Keep the full result. Show both directions of an extra 10x sensitivity check."""
    end=min(d['last'],d['cutoff'])
    out={}
    for seconds,key in [(300,'five'),(900,'fifteen')]:
        readings=list(first_recent(d['points'].values(),seconds,end))
        kinds=Counter(k for _,k,_ in readings)
        moves=[m for _,k,m in readings if k=='observed']
        out[key]=dict(matched=len(moves),higher=sum(m>0 for m in moves),extremes=kinds['extreme'],
            median=median(moves) if moves else None)
    return out


def example(d,folder):
    file=folder/'outlier-check.json'
    if not file.is_file() or file.resolve()!=file:return None
    try:
        o=json.loads(file.read_text('utf8'))
        key=o['token']
        p=d['points']['first-'+key]
        r=next(t for t in d['reviews'] if t['cycle']==o['cycle'] and t['token']==key and t['at']==p['at'])
        h=p['horizons']['900']
        if not (o['start']==p['at']==r['at'] and o['price']==p['price']==r['price'] and p['cycle']==o['cycle']
            and not r['faults'] and r['approved'] is False and r['gap'] is None
            and set(r['vetoes'])=={'RUG_GUARD','MACRO_CHIEF'} and r['yes']==o['yes']==1
            and p['at']+900<=h['observed']<=h['received']<p['at']+960
            and h['observed']==o['seen'] and h['move']==o['mark'] and h['move']>=900
            and h['received']<o['check']<=min(d['last'],d['cutoff'])
            and o['depth']==0 and o['after']>0 and o['price']>0 and o['after']<o['price']*0.1
            and r['values']['largest_pct']==o['largest'] and r['values']['top10_pct']==o['top10']):return None
        fields=('mark','largest','top10','depth','vol','liquidity','check','start','seen','price','after')
        if not all(real(o[k]) for k in fields):return None
        return dict(ratio=1+o['mark']/100,minutes=(o['check']-o['start'])/60,
            largest=o['largest'],top10=o['top10'],depth=o['depth'],volume=o['vol'],
            change=100*(o['after']/o['price']-1),initial_depth=o['liquidity'])
    except (TypeError,KeyError,ValueError,OverflowError,StopIteration):return None


def price_log(d):
    buf=io.StringIO(newline='')
    w=csv.writer(buf)
    w.writerow(['first_review_utc','cycle','anonymous_asset','votes_yes','approved_vote','horizon_minutes',
            'followup_state','displayed_price_move_pct','source_time_utc','arrival_time_utc','executable_proceeds'])
    stamp=lambda t:datetime.fromtimestamp(t,timezone.utc).isoformat(timespec='seconds')
    for seconds in (300,900):
        for p,k,m in first_recent(d['points'].values(),seconds,min(d['cutoff'],d['last'])):
            label=p['token']
            if not re.fullmatch('[0-9a-f]{18}',label):raise ValueError("Invalid token label")
            obs=arr=''
            if m is not None:
                mark=p['horizons'][str(seconds)]
                obs,arr=stamp(mark['observed']),stamp(mark['received'])
            w.writerow([stamp(p['at']),int(p['cycle']),'asset-'+label,int(p['yes']),int(p['approved']),
                        seconds//60,k,m if m is not None else '',obs,arr,'unverified'])
    return buf.getvalue()


def joint_reviews(d):
    """First review per token with both flow votes. Keep the original veto in view."""
    rows={(r['cycle'],r['token']):r for r in d['reviews']}
    out=[]
    for q in sorted(d['points'].values(),key=lambda p:p['at']):
        if q['group']!='both':continue
        r=rows.get((q['cycle'],q['token']))
        if not r or r.get('pool')!=q['pool'] or r['at']!=q['at'] or r['yes']!=q['yes']:continue
        if r['faults'] or r['reference'] or not {'WHALE_TRACKER','VOLUME_ANALYST'}<=set(r['votes']):continue
        impact=r['values'].get('impact_pct')
        if r['approved']:reason='Vote approved'
        elif 'RUG_GUARD' in r['vetoes']:reason='Rug Filter declined'
        elif 'MACRO_CHIEF' not in r['vetoes']:reason='Below 10 votes'
        elif real(impact) and impact>1:reason=f'Price impact {impact:.2f}% exceeded 1%'
        elif r['quote']=='impact':reason='Price impact exceeded 1%'
        elif not r['coverage']['quote']:reason='No verified round trip'
        else:reason='Risk Gate declined'
        h=q['at']+900
        mark=q['horizons'].get('900',{})
        move=mark.get('move')
        if min(d['last'],d['cutoff'])<h+60:price='pending'
        elif (real(move) and -100<=move<=1e40 and h<=mark.get('observed',0)<=mark.get('received',0)<h+60):
            price=f'{move:+.2f}%'
        else:price='unknown'
        out.append(dict(cycle=int(q['cycle']),score=int(q['yes']),reason=reason,price=price))
    return out
