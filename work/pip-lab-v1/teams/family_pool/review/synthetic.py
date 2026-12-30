"""PIP-189 invented observations only."""
from itertools import permutations
def exercise(lib):
    labels=[]
    def expect(title,observed,expected):
        if observed!=expected:
            raise AssertionError((title,observed,expected))
        labels.append(title)
    vote=lib['vote']
    active=[.01,.02,.04,.03,.06,.03,2.2,.70,.002,.65,.04,1.,.01,-.01,100.]
    symbols=['XRPUSDT','SOLUSDT','BTCUSDT','ADAUSDT']
    many=['ADAUSDT','BTCUSDT','SOLUSDT','XRPUSDT']
    votes=vote(symbols,[active]*4,32)
    expect('tie resolution and established symbol',votes,
           [many[0],None,many[0],many[0],many[1],many[0],many[0],None,None,many[0],many[0],many[0]])
    expect('under four histories',vote(symbols,[active]*3+[None],32),[None]*12)
    weak=[.01,-.02,-.03,-.04,.01,-.1,1.,.35,.007,.2,-.2,-1.75,-.1,.01,100.]
    x=vote(symbols,[weak]*4,35)
    expect('fear and oversold boundary',x,
           [None,many[0],None,None,None,None,None,many[0],many[0],None,None,None])
    expect('missing sentiment',vote(symbols,[weak]*4,None)[7],None)
    crash=weak.copy()
    crash[11]=-1.76
    expect('adaptive oversold strict',vote(symbols,[crash]*4,None)[10],many[0])
    expect('adaptive neutral breadth',vote(symbols,[crash]*2+[active]*2,None)[10],None)
    expect('adaptive three fifths',vote(symbols+['DOTUSDT'],[crash]*2+[active]*3,None)[10],'ADAUSDT')
    edge=active.copy()
    edge[1]=.005
    edge[6]=1.25
    edge[7]=.54
    edge[9]=.5
    boundary=vote(symbols,[edge]*4,30)
    expect('strict breakout flow technical and volume boundaries',
           [boundary[i-1] for i in (3,4,6,7,12)],[None]*5)
    edge[6]=2
    expect('activity boundary six hours',vote(symbols,[edge]*4,30)[5],None)
    changed=active.copy()
    changed[2]=.1
    expect('magnitude breaks alphabetical tie',vote(symbols,[changed]+[active]*3,30)[0],symbols[0])

    def picks(names,share=.8,held=()):
        return lib['nominations'](([None if s=='.' else s for s in names],share),set(held))
    x=picks('A.AA.A.....A')
    expect('one activity family plus trend', x[1:], (['A',None,'A'],'A','A'))
    x=picks('..AA.A.....A')
    expect('concentrated activity gets one family', x[1:], ([None,None,'A'],None,'A'))
    x=picks('BBAA.A.....A')
    expect('two families against larger raw vote', x[1:], (['B','B','A'],'B','A'))
    x=picks('BBAA.A.....A',held=('B',))
    expect('no renomination of held choices',x[1:],([None,None,'A'],None,'A'))
    x=picks('BBAA.A.....A',held=('A',))
    expect('remove held before aggregation',x[1:],(['B','B',None],'B','B'))
    x=picks('A.........A.',.60)
    expect('adaptive trend at sixty percent',x[1:],(['A',None,None],None,'A'))
    x=picks('A.........A.',.40)
    expect('adaptive pullback at forty percent',x[1:],(['A','A',None],'A','A'))
    x=picks('BDCA........')
    expect('one raw vote is insufficient',x[1:],(['B','D','A'],None,None))
    x=picks('BBACAA......')
    expect('alphabetical family tie',x[1],['A','B','A'])
    x=picks('ABB.A.......')
    expect('alphabetical raw tie',x[3],'A')
    x=picks('............',None)
    expect('no usable nominations',x[1:],([None,None,None],None,None))

    H=3600
    ticket=lib['ticket']
    expect('standard exact floor',ticket(4262000,426200,3100),420000)
    expect('round down to cents',ticket(4361999,8000000,3100),420000)
    expect('under threshold equity',ticket(4261999,8000000,3100),None)
    expect('reservation limits',ticket(8000000,426199,3100),None)
    expect('own fee sets size',ticket(6262000,8000000,6200),610000)
    expect('standard par costs',lib['settle'](620000,'standard',1.),-8678)
    expect('stress par costs',lib['settle'](620000,'higher',1.),-18585)
    class Synthetic:
        sol='SOL'
        def __init__(self,choices,edits,end):
            self.edits=edits
            self.ballots={}
            for j in range(0,end,6):
                s=choices.get(j)
                self.ballots[j*H]=([s,s]+[None]*10,.5)
        def prices(self,s,t):
            if t%H: raise ValueError('time')
            return self.edits.get((s,t//H),(100.,99.))
    def run(noms,edits=None,mode='standard',end=60):
        tape=Synthetic(noms,edits or {},end)
        return lib['account'](tape,0,end*H,mode,'family')
    s,ratios=run({0:'A',6:'B',12:'C',18:'D',24:'D'},
                   {('A',18):(100.,85.)})
    expect('three different holdings at start of stop hour',s['reviews'][3][1],['A','B','C'])
    expect('same hour slot unavailable',s['reviews'][3][-2:],[ 'full',None])
    expect('free next grid',s['reviews'][4][-2:],['ordered',620000])
    expect('one stop across four fills',(s['sold'],s['stops'],s['fees'],s['reserved']),
           (4,1,8*3100,0))
    expect('balance after price stop',s['net'],-101306-3*8678)
    expect('repriced exposure funded',lib['fixed_higher'](s['positions'],ratios)['sales'],4)
    s,_=run({0:'A',6:'A',12:'A',18:'A',24:'A',30:'A'})
    expect('held name unavailable through expiry decision',s['bought'],2)
    expect('first reentry after sale',s['positions'][1][0],30*H)
    s,_=run({0:'A',6:'B',12:'C'}, {('A',19):(88.,81.),('B',19):(75.,72.)})
    expect('two stops settle together',[r[4] for r in s['positions'][:2]],[19*H,19*H])
    expect('stop realizes worse open',s['positions'][1][5],lib['settle'](620000,'standard',.75))
    s,_=run({0:'A'},{('A',1):(100.,85.)})
    expect('entry hour trigger',s['positions'][0][3:5],['stop',H])
    s,_=run({0:'A'},{('A',25):(111.,85.)})
    expect('scheduled sale precedes low',s['positions'][0][3:5],['time',25*H])
    s,_=run({0:'A',6:'A'},{('A',1):(0.,0.)})
    expect('no charge on missing entry',(s['positions'][0][3],s['bought'],s['fees'],s['net']),
           ('no_entry',1,6200,-8678))
    expect('late threshold priority',s['reviews'][-1][-2],'late')
    s,_=run({0:'A'},{('A',25):(0.,0.)})
    expect('expired gap records missing sale',s['positions'][0][3:5],['exit_missing',25*H])
    expect('expiry gap leaves reservation',(s['net'],s['reserved'],s['available'],s['fees']),
           (None,626200,7373800,3100))
    expect('frozen precedes late',s['reviews'][-1][-2],'frozen')
    expect('unresolved held to end',s['reviews'][-1][1],['A'])
    s,r=run({0:'A',6:'B'},{('A',6):(0.,0.)})
    expect('pending canceled in decision hour',
           [v[3] for v in s['positions']],['held_missing','frozen_pending'])
    expect('reservation release pending',(s['fees'],s['reserved']),(3100,626200))
    expect('missing tie names earliest decision',lib['fixed_higher'](s['positions'],r),
           dict(net=None,sales=0,reason='missing',decision=0))
    s,r=run({0:'A',6:'B',12:'C'},{('A',7):(0.,0.)})
    expect('new entry before first held gap',(s['bought'],s['sold'],s['settled']),(2,1,7991322))
    expect('surviving lot closes',s['positions'][1][3:5],['time',31*H])
    expect('frozen prevents new admissions',s['reviews'][2][-2],'frozen')
    expect('unknown best exclusion',s['without_best'],None)
    expect('fixed stops on first gap',lib['fixed_higher'](s['positions'],r)['sales'],0)
    s,r=run({0:'A',6:'B'},{('A',7):(100.,84.),('B',7):(0.,0.)})
    expect('same hour missing before settled stop',lib['fixed_higher'](s['positions'],r),
           dict(net=None,sales=0,reason='missing',decision=6*H))
    # A prior large drawdown on the frozen tickets makes a later unchanged ticket infeasible.
    attempts=[[j*6*H,'A',620000,'stop',(j*6+1)*H,0] for j in range(4)]
    low={j*6*H:.05 for j in range(4)}
    expect('fixed tickets refuse budget failure',lib['fixed_higher'](attempts,low),
           dict(net=None,sales=3,reason='budget',decision=18*H))
    s,_=run({}, {('SOL',1):(0.,0.)})
    expect('no passive opening',s['sol'],None)
    expect('no sales gives null best',(s['net'],s['best'],s['without_best']),(0,None,None))
    s,_=run({}, {('SOL',4):(0.,0.)})
    expect('endpoint convention on passive gap',s['sol'],-8678)
    return labels


