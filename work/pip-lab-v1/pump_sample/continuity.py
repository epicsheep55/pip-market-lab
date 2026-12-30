"""Post-observation investigation of reserve changes. Does no gap repair."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from accounting_v2 import *
BOUND='ff4cf7905e1216858f4b388d5faece8eac4f7ffdfc02b2c1969f4d22ff157522'
def main():
    mid=(HERE/'Measured.json').read_bytes()
    ck(sha(mid)==BOUND)
    q=json.loads(mid)
    ck(all(sha((HERE/f).read_bytes())==h for f,h in q['code'].items()))
    states={}
    modes=Counter()
    pools=defaultdict(set)
    diagnostics=defaultdict(Counter)
    for t,d in feed(Counter()):
        if canon(t,d)!='kept':continue
        v=decomposition(t,d)
        if t.pool in states:
            (a,b,c),ts,slot,idx,n,typ=states[t.pool]
            dx,dy,dv=d.r1_exact-a,d.r2_exact-b,d.r3_exact-c
            code=('tokens'if dx else 'shuffled'if (dy or dv)and dy+dv==0 else 'effective_quote' if dy or dv else 'unchanged')
            modes[code]+=1
            pools[code].add(t.pool)
            info=diagnostics[code]
            info['longer_gap']+=t.ts-ts>60
            info['same_tx']+=slot==t.slot and idx==t.idx
            info['intervening_tx_event']+=slot==t.slot and idx==t.idx and d.event_n!=n+1
            info['same_slot']+=slot==t.slot
            info['same_second']+=t.ts==ts
            info['changed_base']+=dx!=0
            info['changed_real']+=dy!=0
            info['changed_virtual']+=dv!=0
            info['effective_change']+=dy+dv!=0
            info['absolute_one']+=abs(dy+dv)==1
            info['real_decreased']+=dy<0
            info['virtual_decreased']+=dv<0
            info['from_'+typ]+=1
        states[t.pool]=(v['post'],t.ts,t.slot,t.idx,d.event_n,v['tag'])
    sums=q['counts']['steps']
    ck(sum(modes.values())==sums['comparisons']and modes['unchanged']==sums['match']and modes['tokens']==sums['token_changed'])
    counts={k:len(v)for k,v in pools.items()}
    body=dict(base=BOUND,code=sha(Path(__file__).read_bytes()),modes=modes,pools=counts,diagnostics=diagnostics)
    if sys.argv[1:]==['record']:print(save(HERE/'Continuity.json',encode(body)))
    else:ck((HERE/'Continuity.json').read_bytes()==encode(body))
    print(modes,counts)
    for k in modes:
        if k!='unchanged':print(k,diagnostics[k])
if __name__=='__main__':main()
