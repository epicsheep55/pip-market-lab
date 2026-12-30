"""Offline second read of accepted market states. The addresses are frozen query inputs.
The capture code also derives every tick address with the Solana library.
"""
from pathlib import Path
import sys,struct
H=Path(__file__).resolve().parent
if not (H/'wire.py').exists():sys.path.insert(0,str(H.parent/'depth'))
import wire,interior,compare
from wire import need,key,unpack,disc,number,u64,u128

def offset_value(bitmap,pos):
    need(0<=pos<1024 and len(bitmap)==128,'tick bitmap')
    row=pos//64
    return u64(bitmap,8*row) & (2**(pos%64))!=0

def verify_fills(owner,addr,account,spacing,start,active):
    if account is None:
        need(not active,'initialized array absent')
        return []
    payload=unpack(account,owner,10240)
    signature,public,origin=struct.unpack_from('<8s32si',payload)
    need(signature==disc('TickArrayState') and key(public)==addr and origin==start,'array binding')
    need(payload[-107:]==bytes(107),'unknown layout')
    ticks=[]
    for i in range(60):
        raw=payload[44+168*i:212+168*i]
        idx,nlo,nhi=struct.unpack_from('<iQq',raw)
        delta=nlo+(nhi<<64)
        depth=u128(raw,20)
        need(depth>=abs(delta) and delta>-(2**127)and (depth-delta)%2==0,'liquidity')
        orders=any(struct.unpack_from('<QQ',raw,124))
        need(u128(raw,140)<=2**64 and not any(raw[-12:]),'extension')
        t=start+i*spacing
        if depth or orders:
            need(idx==t and abs(idx)<=443636,'tick location')
            ticks.append(dict(tick=idx,gross=depth,net=delta,orders=orders))
        else:need(idx==0 or idx==t,'inactive index')
    need(len(ticks)==payload[10124] and (len(ticks)>0)==active,'count')
    return ticks

def verify_bank(meta,original,locked,packet,state,ended):
    addresses,settings=locked['request']['params']
    initial,config=original['request']['params']
    need(settings==config and addresses[:30]==initial and len(set(addresses))==len(addresses)==51,'query')
    need(locked['request']|dict(params=original['request']['params'])==original['request'],'method')
    result=wire.header(packet,7)
    all_items=dict(zip(addresses,result['value'],strict=True))
    small=packet|dict(result=result|dict(value=result['value'][:30]))
    shared=wire.checked_bank(meta,original,small,ended,state)
    need(set(meta['groups'])==set(locked['sources'])==set(state['pools'])==set(state['books']),'pools')
    cursor=30;verified=0
    for name,ref in sorted(locked['sources'].items()):
        need(meta['groups'][name]['pool']==ref['pool'])
        s=number(ref['spacing'])
        width=60*s
        low=ref['tick']-ref['tick']%width-width
        need(len(ref['slots'])==3 and 1<=s<=1000)
        for j,part in enumerate(ref['slots']):
            need(part['address']==addresses[cursor+j] and part['start']==low+j*width,'region')
        cursor+=3
        pool=state['pools'][name]
        table=state['books'][name]
        if name in shared:
            interior.shape(pool)
            need(pool['spacing']==s,'spacing')
        else:need(pool['ok']is False and table['label']=='unavailable')
        if table['label']=='unavailable':
            need(set(table)=={'label','why'} and bool(table['why']),'reason')
            continue
        need(low<=pool['tick']<low+3*width,'outside arrays')
        public=meta['program']
        data=unpack(all_items[ref['pool']],public,1544)
        bitmap=data[904:1032]
        levels=[]
        for q in ref['slots']:
            pos=q['start']//width+512
            enabled=offset_value(bitmap,pos)
            levels.extend(verify_fills(public,ref['pool'],all_items[q['address']],s,q['start'],enabled))
            verified+=1
        need(table==dict(label='checked',low=low,high=low+3*width,levels=levels),'array comparison')
        for level in table['levels']:
            need(type(level['orders'])is bool)
            for k in ('gross','net','tick'):number(level[k])
    return dict(pools=len(shared),fields=sum(shared.values()),arrays=verified)
