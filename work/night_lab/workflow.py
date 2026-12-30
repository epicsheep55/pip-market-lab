"""Counterfactual diagnostics only. Does not import the signer, vote, or place orders."""
from collections import Counter
import hashlib
import json
import math
from statistics import median

ROUTE={'LIQUIDITY_WARDEN','SNIPER_EXEC','MACRO_CHIEF','EXIT_MANAGER'}
SOCIAL={'X_SENTIMENT','TG_SCANNER'}
RISK={'RUG_GUARD','MACRO_CHIEF'}


def review_id(r):
    return r['cycle'],r['at'],r['token']


def tag(rows):
    return hashlib.sha256(json.dumps(sorted(map(review_id,rows)),separators=(',',':')).encode()).hexdigest()


def opportunities(votes,chart,dev_rugs,dev_dumps):
    """Maintain the actual Rug Filter and Size Calc checks even in an optimistic bound.
    Grant only the route-dependent checks and, optionally, both social inputs.
    No additional sale, deployer or wallet evidence is invented for the route.
    """
    def can(v):
        return {'POSITION_SIZER'}|RISK <= v and len(v)>=10
    route=(ROUTE if chart else ROUTE-{'SNIPER_EXEC'}) | votes
    # A dev clearance can never undo a detected red flag in this comparison.
    dev=set() if dev_rugs or dev_dumps else {'DEV_WATCHER'}
    return dict(social_only=can(votes|SOCIAL),quote_only=can(route),
                plus_x=can(route|{'X_SENTIMENT'}),plus_both=can(route|SOCIAL),
                plus_dev=can(route|dev),plus_dev_x=can(route|dev|{'X_SENTIMENT'}))


def creator_stage(label,coverage=False):
    """Separate prior report counts from progress through a transaction history."""
    text=(label or '').lower()
    if coverage:return 'complete'
    if '999 signatures' in text or '600 successful' in text:return 'limit'
    if ('creator transactions verified' in text or 'creator transaction check pending' in text
        or 'creator signature check pending' in text):return 'working'
    if any(p in text for p in ('risk','adverse','rug flag','dump','authority still active')):
        return 'concern'
    return 'other'


def direct_samples(records,start,end):
    """Only anonymous counts. Each extra group is disjoint from its original group."""
    window=[r for r in records if start<=r['at']<=end]
    totals=dict(n=len(window))
    for key in ('primary','extra'):
        rows=[r[key] for r in window]
        totals[key]=dict(unique=len({m for row in rows for m in row['active']}),
            matched=sum(r['matched'] for r in rows),active=sum(len(r['active']) for r in rows),
            directional=sum(len(r['directional']) for r in rows),
            seen=sum(bool(r['active']) for r in rows))
    return totals


def flow_breakdown(rows):
    """Overlapping descriptive gaps for the same vote, not independent experiments."""
    result=Counter()
    joint_tokens=set()
    for r in rows:
        if r['reference'] or r['faults']:continue
        v=r['values']
        s=set(r['votes'])
        a,b='WHALE_TRACKER' in s,'VOLUME_ANALYST' in s
        result['smart']+=a
        result['volume']+=b
        result['joint']+=a and b
        def valid(k):
            x=v.get(k)
            return type(x) in (int,float) and math.isfinite(x)
        if a and b:
            joint_tokens.add(r['token'])
            if 'RUG_GUARD' in r['vetoes']:reason='rug'
            elif 'MACRO_CHIEF' in r['vetoes']:
                if r['quote']=='impact' or (valid('impact_pct') and v['impact_pct']>1):reason='impact'
                elif not r['coverage']['quote']:reason='unpriced'
                else:reason='risk'
            elif not r['approved']:reason='votes'
            else:reason='approved'
            result['joint_'+reason]+=1
        if a and not b:
            result['smart_only']+=1
            if not r['full']:result['incomplete']+=1
            if valid('buys_5m') and valid('sells_5m'):
                n=v['buys_5m']+v['sells_5m']
                if n<20 or not 52*n<=v['buys_5m']*100<=85*n:result['mix']+=1
            if valid('volume_median_5m') and v['volume_median_5m']>0 and valid('volume_5m'):
                if v['volume_5m']<1.5*v['volume_median_5m']:result['surge']+=1
            if valid('buy_share_pct') and not 52<=v['buy_share_pct']<=90:result['share']+=1
            if valid('flow_wallets') and v['flow_wallets']<10:result['breadth']+=1
            if valid('wash_pct') and v['wash_pct']>25:result['wash']+=1
        if b and not a:
            result['volume_only']+=1
            if valid('whale_wallets') and v['whale_wallets']<3:result['few']+=1
            if valid('whale_net_usd') and v['whale_net_usd']<750:result['net']+=1
            if valid('whale_dominance_pct') and v['whale_dominance_pct']>50:result['dominant']+=1
            if not valid('whale_wallets') or not valid('whale_net_usd'):result['unverified']+=1
    result['joint_tokens']=len(joint_tokens)
    return result


def pairs(data,end):
    def eligible(pair,key,h):
        view=pair.get('marks',{}).get(str(h),{})
        v=view.get(key)
        return type(v) in (float,int) and math.isfinite(v) and -100<=v<=1e40 and (
            pair['at']+h<=view.get('received',0)<pair['at']+h+60)
    out={}
    for kind in ('narrow','explore'):
        group=[p for p in data['pairs'] if p['kind']==kind and p['at']<=end]
        if kind=='explore':
            # Each token can participate only once across both sides.
            keys=[p[k]['token'] for p in group for k in ('old','new')]
            if len(keys)!=len(set(keys)):continue
        clean=[p for p in group if p['old']['token']!=p['new']['token']]
        if len(clean)!=len(group):continue
        agg=dict(n=len(group),different=len({p['new']['token'] for p in group}))
        for key,h in (('five',300),('fifteen',900)):
            due=[p for p in group if p['at']+h+60<=end]
            matched=[p['marks'][str(h)] for p in due if all(eligible(p,k,h) for k in ('old','new'))]
            diff=[m['new']-m['old'] for m in matched]
            agg[key]=dict(due=len(due),pending=len(group)-len(due),missing=len(due)-len(diff),
                n=len(diff),higher=sum(x>0 for x in diff),lower=sum(x<0 for x in diff),
                tied=sum(x==0 for x in diff),median_diff=median(diff) if diff else None,
                original_up=sum(x['old']>0 for x in matched),alternative_up=sum(x['new']>0 for x in matched),
                positive_outperformance=sum(x['new']>max(0,x['old']) for x in matched),
                median_old=median(m['old'] for m in matched) if diff else None,
                median_new=median(m['new'] for m in matched) if diff else None)
        out[kind]=agg
    return dict(scans=data['cycles'],full=data['full'],started=data['start'],
                errors=sum(data.get('failures',{}).values()),groups=out)


def matched_audit(rows,data):
    if not data or data.get('id')!=tag(rows):return None
    w=data['window']
    if w['total']!=sum(not r['reference'] and not r['faults'] for r in rows):return None
    return w


def heldout(rows,lock,folder):
    """Use only whole cycles after the schedule was fixed, with matching source hashes."""
    if type(lock) is not dict or type(lock.get('cycle')) is not int:return None
    if not all(type(lock.get(k)) in (int,float) and math.isfinite(lock[k]) for k in ('frozen','start')):return None
    if lock['start']<lock['frozen']+30:return None
    names={'core/pipeline.py','data/feeds.py','data/direct_pools.py','data/review_memory.py'}
    if type(lock.get('sha')) is not dict or set(lock['sha'])!=names:return None
    for k in names:
        f=folder/k
        if not f.is_file() or f.resolve()!=f:return None
        if hashlib.sha256(f.read_bytes()).hexdigest()!=lock['sha'][k]:return None
    pre={r['cycle'] for r in rows if r['at']<lock['start']}
    return [r for r in rows if r['cycle']>=lock['cycle'] and r['cycle'] not in pre]
