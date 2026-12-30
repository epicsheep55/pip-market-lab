"""Recalculate released depth tickets, then cross-check the two public ledgers.

This program opens no files on its own. All approved bytes and hashes come
from the caller. Unsupported legs stay absent. Reused-account and fully
locked scenarios are alternative illustrations of the same price path.
"""
from fractions import Fraction as F
from collections import Counter
from hashlib import sha256
from math import floor
from depth_contract import bind
from depth_bounds import P,pair
from affordability_check import one_start,spot
from attribution_read import verify as attribute,unique,reject
import json

DEPOSITS={'existing':0,'target':767350,'two':1521825}
LAMPORT_FEE=50000
TICKET=820000
MINIMUM=420000

def equal(x,y,label='mismatch'):
    if type(x) is bool or type(y) is bool:
        if x is not y:
            raise ValueError((label,x,y))
    elif x!=y:
        raise ValueError((label,x,y))

def parse(block,expected):
    equal(sha256(block).hexdigest(),expected,'unverified summary')
    return json.loads(block.decode('utf-8-sig'),object_pairs_hook=unique,parse_float=reject,parse_constant=reject)

def q(x):
    return None if x is None else F(x)

def check_costs(frames,through,document):
    """No intermediate gaps may be elided from the schedule."""
    expected_openings=list(range(2,through+1))
    equal([row['index']for row in document['openings']],expected_openings,'calendar')
    equal(document['case'],DEPOSITS)
    equal([document[k]for k in ('original','limit','minimum','fee')],[P,TICKET,MINIMUM,LAMPORT_FEE])
    rows=document['rows']
    position=lambda r:(r['index'],r['asset'],r['style'],DEPOSITS[r['case']])
    lookup={position(r):r for r in rows}
    equal(len(lookup),len(rows),'duplicate price row')
    equal(len(rows),18*len(expected_openings),'missing price rows')
    states=Counter()
    groups={name:Counter()for name in DEPOSITS}
    matched=[]
    for meta in document['openings']:
        i=meta['index']
        begin=frames[str(i)+'a']
        end=frames[str(i)+'b']
        for side,packet in [('first',begin),('second',end)]:
            equal(meta[side+'_time'],packet['clock'],'bank time')
            equal(meta[side+'_slot'],packet['bank'],'bank slot')
        m,n=spot(begin),spot(end)
        equal(q(meta.get('begin')),None if m is None else 1000*m,'begin mark')
        equal(q(meta.get('end')),None if n is None else 1000*n,'end mark')
        if m is not None:
            for name,D in DEPOSITS.items():
                original=P+m*(D+LAMPORT_FEE)
                maximum=floor(TICKET-m*(D+LAMPORT_FEE))
                stake=min(P,maximum)if maximum>=MINIMUM else None
                t=meta['accounts'][name]
                equal(t['within'],original<=TICKET)
                equal(t['maximum'],maximum)
                equal(t['adjusted'],stake)
                equal(q(t['reserve']),D*m)
                equal(q(t['open_fee']),LAMPORT_FEE*m)
                equal(q(t['unadjusted']),original)
                equal(q(t['headroom']),TICKET-original)
                equal(q(t['threshold']),F(1000*(TICKET-P),D+LAMPORT_FEE))
        for calc in one_start(i,frames):
            style='bridge'if calc['via']else 'direct'
            D=calc['deposit']
            r=lookup.pop((i,calc['coin'],style,D))
            stake=calc['ticket']['stake']
            equal(r.get('size'),stake,'stake')
            leg=r.get('leg') or {}
            for rec,source in [('leg','resized'),('original','original')]:
                child=r.get(rec) or {}
                expected=calc[source] or {}
                equal(child.get('quantity'),expected.get('lot'),(rec,'quantity',i))
                equal(child.get('sale'),expected.get('sale'),(rec,'sale',i))
            complete=calc['result']['state']=='measured'
            equal(r['state']=='complete',complete)
            states[r['state']]+=1
            groups[r['case']][(style,'scheduled')]+=1
            if complete:
                groups[r['case']][(style,'priced')]+=1
                y=leg['sale']
                total=stake+(LAMPORT_FEE+D)*m+LAMPORT_FEE*n
                delta=y-total
                reported=r['outcome']
                equal(reported['sale'],y)
                equal(reported['before_charges'],y-stake)
                equal(q(reported['exit_fee']),LAMPORT_FEE*n)
                equal(q(reported['after_fees']),delta+m*D)
                equal(q(reported['after_deposit']),delta)
                equal(delta,calc['result']['net'])
                sign='favorable'if delta>0 else 'unfavorable'if delta<0 else 'even'
                equal(reported['result'],sign)
                groups[r['case']][(style,sign)]+=1
                if reported['break_even'] is not None:
                    # Equality is not a positive gain. Nonintegral costs force ceil.
                    if total.denominator!=1:equal(reported['break_even'],floor(total)+1)
            else:
                equal(r.get('outcome'),None,'omission has outcome')
        if i==through and m and n:
            for asset in ('JUP','RAY','PYTH'):
                a,b=[pair(begin,end,asset,via)for via in (False,True)]
                if a['later'] is None or b['later'] is None:continue
                gap=a['later']-b['later']
                matched.append(dict(asset=asset,principal=P,direct=a['later'],bridge=b['later'],
                    sale_gap=gap,same_state_gap=(a['same']-b['same'] if a['same'] and b['same'] else None),
                    idle_010_sol=10000000*(n-m),reused_contributions=[
                        r['later']-P-2*LAMPORT_FEE*n for r in (a,b)],
                    strict_resale_against_idle=floor(P+2*LAMPORT_FEE*n)+1,
                    strict_resale_against_entry=floor(P+LAMPORT_FEE*(m+n))+1))
    equal(len(lookup),0)
    for case,g in groups.items():
        for style in ('direct','bridge'):
            for kind in ('scheduled','priced','favorable','unfavorable','even'):
                equal(g[style,kind],document['coverage'][case][style][kind],(case,style,kind))
    return dict(cost_rows=len(rows),states=dict(states),matched_latest=matched)


def period_records(document,through):
    """Return independent row values before consulting the owner's balances."""
    terms={(r['index'],r['asset'],r['style'],r['case']):r for r in document['rows']}
    schedules={r['index']:r for r in document['openings']}
    stop=[]
    predictions={}
    for style in ('direct','bridge'):
        for asset in ('JUP','RAY','PYTH'):
            for option in ('reuse','new'):
                for series in ('reset','carry'):
                    cash=7667100
                    native=10000000
                    tied=0
                    rounds=0
                    halted=False
                    for i in range(3,through+1):
                        k=(series,style,asset,option,i)
                        rec=predictions[k]={'state':'stopped'}
                        if halted:continue
                        if series=='reset':
                            cash=7667100
                            native=10000000
                            tied=rounds=0
                        case='existing'if option=='reuse' or tied else ('target'if style=='direct'else 'two')
                        D=DEPOSITS[case]
                        w=schedules[i]
                        p,q0=q(w.get('begin')),q(w.get('end'))
                        note=terms[i,asset,style,case]
                        rec.update(state='unknown',case=case,start={
                            'cash':cash,'free':native,'rounds':rounds,'fees':rounds*100000,'tied':tied})
                        if p and q0:
                            p,q0=p/1000,q0/1000
                            rec.update(begin=1000*p,end=1000*q0)
                            gap=w['second_time']-w['first_time']
                            valid=(900<=gap<=1140 and w['second_slot']>w['first_slot'])
                            if valid:
                                cap=min(TICKET,(cash+native*p)/10)
                                stake=note.get('size')
                                valid_funding=(stake is not None and stake>=MINIMUM and cash>=stake
                                    and native>=D+LAMPORT_FEE+1150000 and MINIMUM+(5000000+LAMPORT_FEE)*p<=cap
                                    and stake+(D+LAMPORT_FEE)*p<=cap)
                                if not valid_funding:
                                    rec.update(state='rejected')
                                elif note['state']=='complete':
                                    sale=note['leg']['sale']
                                    idle=native*(q0-p)
                                    vs_idle=sale-stake-(D+2*LAMPORT_FEE)*q0
                                    original=cash+native*p
                                    rec.update(state='priced',stake=stake,quantity=note['leg']['quantity'],sale=sale,cap=cap,initial_value=original,position=vs_idle,
                                        existing_change=idle,liquid_move=vs_idle+idle,change_mark=(D+LAMPORT_FEE)*(p-q0),
                                        terminal=original+idle+vs_idle,unchanged=original+idle,fees=100000*q0,gross=sale-stake,
                                        before_setup=sale-stake-100000*q0,
                                        withheld=(tied+D)*q0,release_value=q(note['outcome']['after_deposit']))
                                    cash+=sale-stake
                                    tied+=D
                                    native-=D+2*LAMPORT_FEE
                                    rounds+=1
                                    rec['balance']={'cash':cash,'free':native,'rounds':rounds,'fees':100000*rounds,'tied':tied}
                                    equal(cash+native*q0-original,idle+vs_idle,'cash conservation')
                                    equal(vs_idle-rec['release_value'],(D+LAMPORT_FEE)*(p-q0),'fee attribution')
                        if rec['state']=='unknown' and series=='carry':
                            stop.append(i)
                            halted=True
    return predictions,dict(Counter(stop))

def balance_check(mine,schedule,records,mapping):
    equal(records['through'],schedule)
    equal((records['cash'],records['native']),(7667100,10000000))
    outputs={}
    matched=0
    for kind in ('reset','carry'):
        touched=set()
        outcomes=Counter()
        for path in records[kind]['paths']:
            raw=path['option']
            option='reuse'if raw=='reuse'else 'new'
            asset,style=path['asset'],path['style']
            equal([r['index']for r in path['rows']],list(range(3,schedule+1)))
            for r in path['rows']:
                k=(kind,style,asset,option,r['index'])
                equal(k in touched,False,'repeated scenario')
                touched.add(k)
                want=mine[k]
                equal((r['asset'],r['style'],r['option']),(asset,style,raw))
                equal(r['state'],want['state'],k)
                outcomes[r['state']]+=1
                if r['state']=='stopped':continue
                equal(r['case'],want['case'])
                equal(r['start'],want['start'],('prior',k))
                if r['state']=='priced':
                    equal(r['balance'],want['balance'])
                    opening=floor((5000+want['initial_value'])/10000)
                    closing=floor((5000+want['terminal'])/10000)
                    equal(r['delta']['first_cents'],opening)
                    equal(r['delta']['last_cents'],closing)
                    equal(r['delta']['display_change'],closing-opening)
                    for dst,src in mapping.items():
                        value=r[dst] if '.'not in dst else r['delta'][dst.split('.')[1]]
                        equal(q(value),want[src],(dst,k))
                        matched+=1
        equal(len(touched),12*(schedule-2))
        equal(dict(outcomes),records[kind]['count'])
        outputs[kind]=dict(outcomes)
    return dict(priced_fields=matched,states=outputs)

def compare(packets,score_hashes,cost_bytes,cost_hash,balance_bytes,balance_hash,through,mapping):
    """No data fetching or access to unknown windows."""
    equal(through in (8,9),True)
    frames,approved=bind(packets)
    equal(list(frames),[str(i)+s for i in range(1,through+1)for s in ('a','b')])
    cost=parse(cost_bytes,cost_hash)
    equal(cost['through'],through)
    truth={k+'.json':v for k,v in approved.items()if k[0]!='1'}
    truth.update({str(k)+'.json':v for k,v in score_hashes.items()})
    equal(cost['files'],truth,'cross-ledger source identity')
    summaries=check_costs(frames,through,cost)
    records,stops=period_records(cost,through)
    baseline=attribute(cost_bytes,cost_hash,through)
    owner=parse(balance_bytes,balance_hash)
    equal(owner['source'],cost_hash)
    equal(owner['plan'],baseline['protocol'])
    measures=balance_check(records,through,owner,mapping)
    return dict(through=through,cost_digest=cost_hash,balance_digest=balance_hash,first_unknown=stops,
        inputs=truth,coverage=summaries,attribution=measures,links=baseline['links'])

FIELDS={"stake":"stake","begin":"begin","end":"end","cap":"cap","quantity":"quantity","received":"sale","marginal":"position","offset":"change_mark","conversion":"release_value","delta.idle":"existing_change","delta.change":"liquid_move","delta.opening":"initial_value","delta.closing":"terminal","delta.relative":"position","delta.deposit":"withheld","delta.gross":"gross","delta.fees":"fees","delta.idle_end":"unchanged","delta.credited":"before_setup"}
