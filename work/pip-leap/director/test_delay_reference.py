"""Invented data for the delayed-entry reference. No observations, services or writes."""
from delay_reference import Q,DUE,NAMES,TEAMS,compare,quartet,PRIMARY
from copy import deepcopy

def vector():
    rows={}
    for i,due in enumerate(DUE):
        by={}
        for token,team in TEAMS.items():
            spread=Q(1,100)
            leader=token in {'ETH','ORCA'}
            mark=100+(i%4==1 and leader)*3+(i%4==3 and leader)*2
            by[token]=[dict(symbol=token+'USDT',base=token,team=team,quote='USDT',at=due,
                valid_until=due+120,bid=mark-spread,ask=mark+spread,bid_size=1,ask_size=1,
                yes=12,waiting=0,min_order=5,passed=True,vetoes=[],
                votes=[dict(agent=role,vote='YES')for role in sorted(NAMES)])]
        rows[i]=dict(index=i,scheduled=due,as_of=due,sent=due+1,received=due+2,
                     started=DUE[0]-10,state='ready',cycle=i+1,rows=by,checked=due,seal='a'*64,packet_sha256='b'*64,
                     health=dict(checked_at=due,healthy=True,guardian_fresh=True,supervisor_fresh=True,
                                 workers_online=12,workers_with_recent_ballots=12,mode='watch-only'))
    return rows

def vote(x,role,choice):
    for q in x['votes']:
        if q['agent']==role:q['vote']=choice
    x['yes']=sum(r['vote']=='YES'for r in x['votes'])
    x['waiting']=sum(r['vote']=='WAIT'for r in x['votes'])
    x['vetoes']=[r['agent']for r in x['votes'] if r['vote']!='YES'and r['agent']in ('MARKET_RISK','LIQUIDITY_DATA')]
    x['passed']=x['yes']>=10 and not x['waiting'] and not x['vetoes']

def test():
    dataset=vector()
    assert len(set(DUE))==48 and DUE[-1]-DUE[0]==62400
    assert [DUE[i+1]-DUE[i] for i in range(47)].count(2400)==5
    main=compare(dataset)
    assert len(main['joint'])==12
    for key in main['summary']:
        s=main['summary'][key]
        assert s['criteria']=='met' and s['gate_fails']['entry_min']==12 and not s['clearing']
        assert s['primary']['leader']==Q(10199,10001)*Q(499,500)-1
        assert s['primary']['gap']==Q(160,10001)*Q(499,500)
        assert all(z['n']==10 for z in s['exclude_block'].values())
    # Same complete synthetic input convention as the released test_delay.fixture(0).
    fixture=deepcopy(dataset)
    for i in range(4):
        a=DUE[i]+2
        f=fixture[i]
        f.update(sent=a,received=a+1,checked=a-.08,as_of=a,started=DUE[0]-90)
        f['health']['checked_at']=a-1
        for name,q in f['rows'].items():
            mid=100+(name in ('BNB','RAY'))*([0,5,0,4][i])
            q[0].update(at=a-1,valid_until=a+119,bid=mid-.02,ask=mid+.02,bid_size=19,ask_size=15)
    standard=compare(fixture,through=1)
    assert standard['rows']['majors'][0]['chosen']=='BNB'
    assert standard['rows']['related'][0]['chosen']=='RAY'
    assert standard['summary']['majors']['primary']['leader']==Q(499,500)*Q(10398,10002)-1
    # A health check 14 seconds before process check and 14 seconds before a send is too old.
    late=deepcopy(fixture)
    late[0].update(checked=DUE[0]+15,sent=DUE[0]+29,received=DUE[0]+31)
    assert compare(late,1)['summary']['majors']['primary']['n']==0
    for patch in ({'checked_at':DUE[0]-1},{'mode':'other'},{'healthy':1},
                  {'workers_online':True},{'guardian_fresh':False},{'supervisor_fresh':False}):
        faulty=deepcopy(fixture[0]);faulty['health'].update(patch)
        assert quartet({**fixture,0:faulty},0,PRIMARY)['status']=='missing'
    f=deepcopy(fixture[0])
    f.update(sent=DUE[0]+16,received=DUE[0]+24)
    assert quartet({**fixture,0:f},0,PRIMARY)['status']=='paired'
    f['sent']+=Q(1,1000)
    assert quartet({**fixture,0:f},0,PRIMARY)['status']=='missing'
    for name,value in (('cycle',True),('cycle',0),('seal','g'*64),('started',DUE[0]+2),('index',False)):
        bad=deepcopy(fixture[0]);bad[name]=value
        assert quartet({**fixture,0:bad},0,PRIMARY)['status']=='missing'
    original=main['rows']['majors'][0]
    def one(changes):
        return quartet({**dataset,**changes},0,PRIMARY)
    def edit(i,f,k='ETH'):
        v=deepcopy(dataset[i])
        f(v['rows'][k][0])
        return one({i:v})
    later=edit(2,lambda x:vote(x,'MARKET_RISK','NO'))
    assert later['cases']==original['cases'] and later['chosen']==original['chosen']=='ETH' and not later['durable']
    earlier=edit(1,lambda x:vote(x,'MARKET_RISK','WAIT'))
    assert earlier['chosen']=='BNB' and len(earlier['members'])==4
    unknown=edit(2,lambda x:x.update(min_order=None))
    assert unknown['status']=='paired' and unknown['gates']['entry_min'] is None and not unknown['necessary']
    # A bid at 1000 and opening ask at 998 gives exact zero after one allowance.
    a,b=map(deepcopy,[dataset[2],dataset[3]])
    a['rows']['ETH'][0].update(ask=998,min_order=Q(41,50),ask_size=Q(41,49900))
    b['rows']['ETH'][0].update(bid=1000,ask=1001,min_order=Q(410,499),bid_size=Q(41,49900))
    z=one({2:a,3:b})
    assert z['cases']['20']['leader']==0 and z['necessary']
    b['rows']['ETH'][0]['bid_size']-=Q(1,10**10)
    assert not one({2:a,3:b})['necessary']
    for i in range(4):
        for k in ['ETH','XRP']:
            v=deepcopy(dataset[i])
            v['rows'][k].append(deepcopy(v['rows'][k][0]))
            q=one({i:v})
            assert q['status']=='missing' and q['chosen']==('ETH' if i>=2 else None)
    v=deepcopy(dataset[1])
    for c in PRIMARY:
        if c!='ETH':vote(v['rows'][c][0],'LIQUIDITY_DATA','NO')
    assert one({1:v})['status']=='single'
    vote(v['rows']['ETH'][0],'LIQUIDITY_DATA','NO')
    assert one({1:v})['status']=='empty'
    p=deepcopy(dataset)
    for j in range(1,4):p[j*4]['rows']['ETH']=[]
    for j in range(4,8):p[j*4]['rows']['RENDER']=[]
    h=compare(p)
    assert h['joint']==[0,8,9,10,11]
    assert h['summary']['majors']['criteria']=='incomplete'
    assert h['summary']['related']['primary']['n']==8
    for n in (3,7):p[n]['rows']['ETH'][0].update(bid=90,ask=91)
    assert compare(p)['summary']['majors']['criteria']=='incomplete'
    p[4]=dataset[4]
    assert compare(p)['summary']['majors']['criteria']=='failed'
    return 'Strict paired comparisons, timing, later veto, ties, membership, unknown floors and omission tests passed.'

if __name__=='__main__':print(test())
