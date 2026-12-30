"""Adjudicate R23 claims on completed ballots. Preserve all original assignments."""
from test_study_tick import basic,eth
from study_tick import HOME,VERSION,HASHES,spot
from collections import Counter
from itertools import product
import json

def evaluate(bits):
    assert len(bits)==12 and set(bits)<=set('10?')
    v=[spot._vote(name,None if c=='?' else c=='1','synthetic') for name,c in zip(spot.AGENTS,bits)]
    p=spot._tally(v,1)
    return {key:p[key]for key in ('yes','waiting','vetoes','passed')}
def classify(p,avg,opening,bid,ask,anchor15,anchor5,units,low='100.00',high='108.50'):
    packet=basic()
    packet[0]['data']['rows'][0].update(lowPrice=low,highPrice=high,lastPrice=p,openPrice=opening,
        priceChange='0.00',priceChangePercent='0.000',quoteVolume=avg,volume='500000',lastQty='10',
        weightedAvgPrice=f'{int(avg)/500000:.8f}',bidPrice=bid,askPrice=ask,bidQty=units,askQty=units)
    for i,d in enumerate(packet[2][:-1]):d['data']['rows'][0][3]=anchor15 if i==0 else anchor5
    source=eth(packet)
    sample=source['results']['full']
    assert not sample['ballots_disagree']
    a=source['mask']
    b=sample['votes'][0][1]
    return dict(old=a,up=b,old_evaluation=evaluate(a),new_evaluation=evaluate(b),
                combinations=source['combinations'],in_book_directions=source['inbook'],
                changed=[v for i,v in enumerate(spot.AGENTS) if a[i]!=b[i]],
                state=sample['state'],price_only_state=source['results']['price']['state'])
def verify():
    table={format(i,'012b'):evaluate(format(i,'012b'))for i in range(4096)}
    raw=[m for m in table if m.count('1')>=10]
    yes=[m for m in table if table[m]['passed']]
    assert all(table[m]['passed']==(m.startswith('11') and m.count('1')>=10) for m in table)
    h=Counter(sum(a!=b for a,b in zip(x,y)) for x,y in product(yes,yes))
    counts=Counter(table[m]['yes']for m in yes)
    assert counts=={10:45,11:10,12:1}
    assert (len(raw),len(yes),sum(h.values()),max(h))==(79,56,3136,4)
    original={m:table[m]for m in ('001111111111','110011111111','000111111111')}
    assert [v['passed']for v in original.values()]==[False,True,False]
    swap=classify('106.00','53000500','106.00','105.99','106.01',105,104.75,'80')
    assert swap['old']=='111101011111' and swap['up']=='111111101101'
    assert swap['state']=='neither' and swap['price_only_state']=='up'
    assert len(swap['changed'])==4 and swap['in_book_directions']==2
    single=classify('105.80','52500000','105.80','105.79','105.81',105,105,'30')
    assert single['state']=='up' and single['changed']==['DIRECTION'] and single['new_evaluation']['passed']
    veto=classify('100.15','50000000','100.15','100.00','100.01',100,100,'80','99.20','100.70')
    assert veto['old_evaluation']['yes']==veto['new_evaluation']['yes']==11
    assert veto['old_evaluation']['passed'] and not veto['new_evaluation']['passed']
    assert veto['new_evaluation']['vetoes']==['LIQUIDITY_DATA']
    waiting=evaluate('1111111111??')
    assert waiting['yes']==10 and waiting['waiting']==2 and not waiting['passed']
    out=dict(method_hash=VERSION,sources=HASHES,mask_order=spot.AGENTS,raw_threshold=len(raw),
             passing=len(yes),by_score=dict(counts),passing_pair_distances=dict(h),ordered_pairs=sum(h.values()),
             original_masks=original,waiting_example=waiting,four_switches=swap,one_switch=single,veto_example=veto)
    p=HOME/'r23-erratum.json'
    data=(json.dumps(out,indent=2)+'\n').encode()
    if p.exists():assert p.read_bytes()==data
    else:
        with p.open('xb')as f:f.write(data)
    print('raw',len(raw),'passing',len(yes),'distances',h,'examples',swap['old'],swap['up'],single['old'],single['up'],veto['old'],veto['up'])
if __name__=='__main__':verify()
