"""No extension observations. Adverse calendar, funding, missing-price and source fixtures."""
import io
import sys
import zipfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from local import H, NAMES, check, ts, sha, decode, original_rules, historical
from money import SIZE, profit, funds, single
from schedule import rankings, calendar, complete, describe


def fake(size=60,updates=None,silent=()):
    def bar(name,t):
        return (updates or {}).get((name,t//H),(100.,100.))
    reviews=[[i*H,7,5,NAMES[0] if i not in silent else None] for i in range(0,size,6)]
    return calendar(reviews,0,size*H,bar)


def rejected(op):
    try:
        op()
    except ValueError:
        return True
    return False


def staged(start,changes):
    return [[start+30*i*H,NAMES[0],start+(30*i+1)*H,start+(30*i+25)*H,'time',v.hex()]
            for i,v in enumerate(changes)]


def zipped(missing=False,wrong=False,invalid=False):
    fakezip=io.BytesIO()
    name=NAMES[0]+'-1h-2026-07'
    ticks=[(ts('2026-07')+i*H)*1_000_000 for i in range(744-int(missing))]
    if wrong:
        ticks[1]=ticks[0]
    lines=[f'{t},100,105,98,100,1,0,100,{int(not invalid)},0,0,0' for t in ticks]
    with zipfile.ZipFile(fakezip,'w',zipfile.ZIP_DEFLATED) as zipout:
        zipout.writestr(name+'.csv','\n'.join(lines)+'\n')
    raw=fakezip.getvalue()
    return raw,(sha(raw)+'  '+name+'.zip\n').encode()


def test():
    labels=[]
    def expect(label,ok):
        check(ok and label not in labels,label)
        labels.append(label)
    rules=original_rules(historical())
    vector=[0.]*15
    vector[9],vector[11]=.39,-1.75
    expect('strict z threshold', rules.score(11,vector,False,.4,None) is None)
    vector[11]=-1.76
    expect('exact low breadth', rules.score(11,vector,False,.4,None)==1.76)
    vector[9]=.4
    expect('strict RSI threshold', rules.score(11,vector,False,.4,None) is None)
    m=[.01,.01,.02]+[0.]*12
    expect('exact high breadth', rules.score(11,m,False,.60,None)==.02)
    expect('middle abstains', rules.score(11,m,False,4/7,None) is None)
    expect('three names insufficient', rules.pick(11,[m]*3+[None]*4,NAMES,None) is None)
    up=[(float(i),float(i),float(i),float(i),10.,2.,5.) for i in range(1,181)]
    inp={s:up[:] for s in NAMES}
    first=rankings(rules,inp,0,12*H)
    expect('original alphabetic tie',first[0][3]==NAMES[0])
    inp[NAMES[0]][168]=None
    second=rankings(rules,inp,0,12*H)
    expect('no current bar leakage',first[0]==second[0] and second[1][3]==NAMES[1])
    a=fake(2928)
    expect('no-stop capacity',len(a['reviews'])==488 and describe(a)['admissible']==484 and len(a['events'])==97)
    b=fake(2928,{(NAMES[0],i):(100.,85.) for i in (1,7,13)})
    expect('three fast stops make 100 reachable',len(b['events'])==100 and b['events'][-1][0]==2898*H)
    expect('busy precedes late',b['reviews'][-1][-1]=='busy')
    expect('idle final clock too late',fake(30, silent=(0,))['reviews'][-1][-1]=='late')
    s=NAMES[0]
    a=fake(updates={(s,1):(100.,85.)})
    expect('stop at entry',a['events'][0][3:]==[H,'stop',(.85).hex()])
    a=fake(updates={(s,6):(71.,70.)})
    expect('gap at open',a['events'][0][3:]==[6*H,'stop',(.71).hex()])
    expect('sale clock unavailable',a['reviews'][1][4]=='busy' and a['events'][1][0]==12*H)
    a=fake(updates={(s,25):(124.,20.)})
    expect('exit low ignored',a['events'][0][3:]==[25*H,'time',(1.24).hex()])
    a=fake(updates={(s,1):None})
    expect('entry missing',a['events'][0][4:] == ['no_entry',None] and a['events'][1][0]==6*H and not complete(a))
    a=fake(updates={(s,6):None})
    expect('missing in review hour',a['events'][0][4]=='held_missing' and a['reviews'][1][-1]=='busy'
           and a['reviews'][2][-1]=='frozen' and not complete(a))
    a=fake(updates={(s,25):None})
    expect('missing exit',a['events'][0][4]=='exit_missing' and not complete(a) and len(a['events'])==1)
    a=fake(updates={('SOLUSDT',15):None})
    expect('interior passive gap',a['sol_ratio'] is None and rejected(lambda:single(a,'extension','small','lower')))
    expect('unrounded 600/499',profit(620000,600/499,2000,3100)==742512-626200 and
           profit(620000,round(600/499,12),2000,3100)==742511-626200)
    expect('floor separately at size',profit(3_100_000_000,1.0023456,2000,3100)!=5000*profit(620000,1.0023456,2000,3100))
    t=ts('2026-08')
    e=staged(t,[1.,1.])
    for sz,(start,p,limit) in SIZE.items():
        loss=10*(p+6200)-start
        expect('exact funding '+sz,funds(e,[loss,0],SIZE[sz],3100)['n']==2)
        expect('one micro short '+sz,funds(e,[loss-1,0],SIZE[sz],3100)['n']==1)
    data=dict(events=staged(t,[.85]*16+[5.]),sol_ratio=(1.).hex())
    r,_=single(data,'extension','small','higher')
    expect('profitable conditional blocked',r['account']['net']==666165 and r['funded_change']==-1770512
           and r['funded']==16 and r['account']['budget_end'] is None)
    data=dict(events=staged(t,[1.6]+[.85]*16+[1.1]),sol_ratio=(1.).hex())
    r,_=single(data,'extension','small','higher')
    expect('omission independently rechecks budget',r['account']['budget_end'] is not None and r['no_sale_end'] is None)
    data=dict(events=staged(ts('2026-09')-6*H,[1.1,1.1]),sol_ratio=(1.).hex())
    r,d=single(data,'extension','small','standard')
    aug,sep=r['monthly'][:2]
    expect('sale month allocation',aug['n']==0 and aug['open_cost']==623100 and sep['n']==2 and
           aug['cash_end']+aug['open_cost']==aug['end']==sep['opening'] and sep['open_cost']==0)
    expect('earliest best tie',d['omitted_decision']==ts('2026-09')-6*H and d['omitted_month']=='2026-09')
    data=dict(events=staged(t,[.99,.98]),sol_ratio=(1.).hex())
    r,d=single(data,'extension','small','standard')
    expect('all losing omit nothing',r['account']['no_month_n']==r['account']['no_sale_n']==2)
    z,side=zipped()
    expect('zero taker with positive activity',len(decode(z,side,s,'2026-07'))==744)
    expect('wrong checksum',rejected(lambda:decode(z,b'wrong',s,'2026-07')))
    for tag in ('missing','wrong','invalid'):
        z,side=zipped(**{tag:True})
        expect('reject source '+tag,rejected(lambda:decode(z,side,s,'2026-07')))
    return dict(passed=len(labels),tests=labels)


if __name__=='__main__':
    print(test())
