"""Offline comparison only. Does not call a broker or place orders."""
from pathlib import Path
from fractions import Fraction
from collections import Counter
import runpy, json, hashlib, re
HERE=Path(__file__).resolve().parent
S=runpy.run_path(str(HERE.parent/'screen.py'))
need=S['need']
clock=S['clock']
second=S['second']
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def calculate():
    path=HERE/'Observed.json'
    p=S['rules']['decode'](path.read_bytes())
    need(digest(path)=='4d72ccbb037f244e431b2eb25215912d02d0c325a2619b05e6c8e0024b87b865','Wrong receipt')
    need(p['research_only'] is True and p['orders']==0 and p['inside'] is True and p['is_open'] is True,'Invalid capture')
    need(p['program']==digest(HERE/'read_once.py') and p['plan']==digest(HERE/'Plan.md'),'Changed evidence')
    ts=[clock(p[k])for k in ('started','checked','news_seen','quote_requested','quote_seen')]
    at=ts[-1]
    need(min(ts)>=clock('2026-12-30T17:40:00Z') and ts==sorted(ts) and at<clock('2026-12-30T17:45:00Z'),'Out of window')
    need(0<=at-clock(p['clock'])<=30*second and 0<=ts[1]-clock(p['since'])-86400*second<second,'Clock mismatch')
    need(p['source']=='Alpaca Trading Paper' and p['feed']=='iex' and p['currency']=='USD','Unrecognized source')
    ranks=S['load']('AppMovers.json')
    selected=p['movers']
    classes={}
    for side in ('gainers','losers'):
        rows=selected[side]
        names=[x['symbol'] for x in rows]
        need(names==(['DFLI','CYCU','NWGL','JLHL','INTZ'] if side=='gainers' else ['LXEH','WXM','LNKS','JEM','FFAI']),'Roster mismatch')
        for x in rows:
            need({k:x[k] for k in ('symbol','price','percent_change')} in ranks[side],'Price label mismatch')
            classes[x['symbol']]=x['status']
    core=sorted(set(S['roster'])-S['review'])
    syms=sorted(S['roster']+list(classes))
    need(p['symbols']==syms and set(p['quote_page']['quotes'])<=set(syms),'Mismatched quote symbols')
    page=p['news_page']
    need(page['more'] is False and len(page['news'])<50,'Partial news page')
    ids=set()
    day=Counter()
    now=Counter()
    since=clock('2026-12-30T14:30:00Z')
    for a in page['news']:
        pub=clock(a['created_at'])
        need(a['source'] in ('fiscal.ai','benzinga') and at-86400*second<=pub<=clock(a['updated_at'])<=ts[2],'News timing')
        need(type(a['id'])is int and a['id']>0 and a['id'] not in ids and type(a['symbols'])is list and all(re.fullmatch('[A-Z0-9.:-]{1,18}',s) for s in a['symbols']),'News labels')
        ids.add(a['id'])
        tied=set(a['symbols']).intersection(syms)
        need(bool(tied),'News without a relevant symbol')
        day.update(tied)
        if pub>=since:now.update(tied)
    out=[]
    for sym in list(classes)+core:
        row=dict(symbol=sym,group='movers' if sym in classes else 'regular',news_24h=day[sym],news_session=now[sym],
                 listing_flag=classes.get(sym),usable=False,reason='missing')
        out.append(row)
        q=p['quote_page']['quotes'].get(sym)
        if not q:continue
        if q.get('ax')!='V' or q.get('bx')!='V' or q.get('z')!='C' or q.get('c')!=['R'] or any(q.get(k,v)!=v for k,v in dict(country='US',primary='XNAS',symbol=sym,S=sym,feed='iex',currency='USD',venue='IEX').items()):
            row.update(reason='identity or condition')
            continue
        b,a=(S['rules']['value'](q[k]) for k in ('bp','ap'))
        if b>=a or not all(type(q.get(k)) is int and 0<q[k]<=10**9 for k in ('as','bs')):
            row.update(reason='price or size')
            continue
        gap=Fraction(20000)*(Fraction(a)-Fraction(b))/(Fraction(a)+Fraction(b))
        elapsed=at-clock(q['t'])
        state='old' if elapsed>5*second else 'future' if elapsed<0 else 'wide' if gap>25 else 'pass'
        row.update(usable=state=='pass',reason=state,bid=format(b,'f'),ask=format(a,'f'),age_ns=elapsed,
                   quoted_utc=q['t'],spread_bps=format(float(gap),'.4f'),spread_pass=gap<=25,
                   immediate_shortfall_pct=format((a-b)*100/a,'.5f'))
    groups={}
    for k in ('regular','movers'):
        r=[x for x in out if x['group']==k]
        groups[k]=dict(total=len(r),passed=sum(x['usable']for x in r),fresh=sum(x['reason'] in ('wide','pass')for x in r),
                       tagged_today=sum(bool(x['news_session']) for x in r),tagged_24h=sum(bool(x['news_24h']) for x in r),
                       spread_pass_any_age=sum(x.get('spread_pass',False)for x in r),statuses=dict(Counter(x['reason'] for x in r)),
                       symbols=[x['symbol']for x in r if x['usable']])
    return dict(research_only=True,orders=0,source='Alpaca Trading Paper',market='IEX',asof=p['quote_seen'],leader_time=ranks['asof_utc'],
                input_sha256=digest(path),news_rows=len(ids),under_review=sorted(S['review']),groups=groups,rows=out)
if __name__=='__main__': print(json.dumps(calculate(),sort_keys=True,indent=2))
