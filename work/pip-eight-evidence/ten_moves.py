"""Market movement after the actual ten-vote decisions. No access to wallet or network."""
from collections import defaultdict
import time,sys
import native as n
import follow_prices as f
import morning as am
from native import ok

LOCK='ten-moves-plan.json'
PRE=n.stamp('2026-12-26T02:00')
FILES=['ten_moves.py','TenMoves.md','test_ten_moves.py','morning.py','follow_prices.py','wallet_votes.py','replay.py']


def design():
    d=n.read(LOCK)
    ok(am.START<d['time']<PRE and d['files']==n.hashes(FILES),'follow-up plan changed')


def follow(votes,tape,through):
    ok(all(a['t']<=b['t']for a,b in zip(tape,tape[1:])),'point order')
    index=defaultdict(list)
    source={}
    for p in tape:
        k=p['cycle'],p['token']
        ok(k not in source and p['t']<=through,'duplicate or future')
        source[k]=p
        index[p['pool']].append(p)
    cases=[]
    keys=set()
    for v in votes:
        if not (am.START<=v['t']<f.END and v['good'] and v['market'] and not v['watch'] and v['ten']):continue
        k=v['cycle'],v['tag']
        ok(k not in keys and k in source,'repeated or missing decision')
        keys.add(k)
        p=source[k]
        ok(p['good'] and not p['watch'] and p['digest']==v['hash'] and p['t']==v['t']
           and p['real']==v['approved'] and p['obs']<=p['t'] and p['p']>0
           and 10<=len(v['y'])<=12 and len(set(v['y']))==len(v['y']),'different vote')
        s=dict(t=v['t'],tag=v['tag'],pool=p['pool'],price=p['p'])
        def move(m):return f.follow(s,index[s['pool']],m,through)
        cases.append(dict(time=am.local(s['t']),token=p['symbol'],yes=len(v['y']),passed=v['approved'],
                          early=s['t']<PRE,short=move(15),hour=move(60)))
    return cases


def current():
    design()
    f.verify()
    parts=[i for i in (3,4) if (n.ROOT/f'follow-prices-{i}.json').exists()]
    if not parts:return None
    j=max(parts)
    f.report(j)
    packet,all_rows=f.w.inputs(j)
    selected=n.read(f'wallet-votes-{j}.json')['rows']
    ok(len(selected)==len(all_rows),'vote sources')
    tape=packet['rows']
    rows=follow(selected,tape,packet['through'])
    return dict(rows=rows,through=n.iso(packet['through']))


if __name__=='__main__':
    if sys.argv[1]=='seal':
        now=time.time()
        ok(now<PRE and not (n.ROOT/LOCK).exists(),'too late')
        print(n.write(LOCK,dict(time=now,files=n.hashes(FILES))))
    else:
        obs=current()
        print('No eligible observation' if obs is None else (obs['through'],len(obs['rows']),obs['rows'][:3]))
