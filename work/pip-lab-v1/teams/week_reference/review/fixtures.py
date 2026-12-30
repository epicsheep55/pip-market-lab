"""Synthetic eligibility, anchoring, timing, arithmetic and budget assertions."""
from fractions import Fraction

def exercise(src):
    checks=[]
    def verify(name,actual,expected):
        if actual!=expected:
            raise AssertionError((name,actual,expected))
        checks.append(name)
    class MadeUp:
        ref=sol='REF'
        def __init__(self):
            self.edits={}
        def bar(self,s,t):
            if t%3600:
                raise ValueError('misaligned')
            o,l,c=self.edits.get(t//3600,(10.,9.,10.))
            return (o,max(c,o),l,c,1.,1.,.5)
    m=MadeUp()
    def gate():
        return src['directions'](m,0,86400)[0]
    verify('tie day',gate(),(-168*3600,10.,-3600,10.,False))
    m.edits[-168]=(8.,8.,14.)
    m.edits[0]=(1.,1.,1.)
    verify('strict rise from open ignores midnight',gate()[-1],True)
    m.edits[-5]=(0.,0.,0.)
    verify('gap inside week',gate()[-1],None)
    m.edits.clear()
    m.edits[-1]=(100.,7.,9.)
    verify('decline by last close',gate()[-1],False)
    verify('18h uses midnight',src['anchor'](18*3600),0)
    verify('new day uses new anchor',src['anchor'](24*3600),86400)
    m.edits.clear()
    price=lambda:src['event_price'](m,'REF',0,12)
    m.edits[13]=(12.,7.,10.)
    verify('scheduled opening before low',price(),('time',46800,1.2))
    m.edits[1]=(10.,8.5,9.)
    verify('entry stop inclusive',price(),('stop',3600,.85))
    m.edits[1]=(0.,0.,0.)
    verify('missing entry',price(),('no_entry',3600,None))
    m.edits.clear()
    m.edits[6]=(7.,6.,8.)
    verify('adverse opening',price(),('stop',21600,.7))
    m.edits[6]=(0.,0.,0.)
    verify('intermediate missing',price(),('unpriced',21600,None))
    verify('original benchmark uses endpoints',src['benchmark'](m,0,14*3600),-8678)
    m.edits.clear()
    m.edits[13]=(0.,0.,0.)
    verify('missing exit',price(),('unpriced',46800,None))
    verify('benchmark missing endpoint',src['benchmark'](m,0,14*3600),None)
    verify('stress arithmetic',src['level'](620000,1,True),-18585)
    verify('budget floor',src['stake_from'](4261999),0)
    verify('ticket below larger reallocation',src['allowed'](8_000_000,420000,3100),True)
    verify('standard threshold',src['allowed'](6_262_000,620000,3100),True)
    verify('adverse threshold',src['allowed'](6_262_000,620000,6200),False)
    def choice(t,v,k=True,sym='REF',r='time',n=620000):
        return dict(decision=t,symbol=sym,entry=t+3600,stamp=t+86400,stake=n,keep=k,reason=r,
                    net=v,adverse=v)
    e=[choice(0,1),choice(24*3600,-5,False),choice(48*3600,9),choice(72*3600,3,True,'OTHER')]
    total,mixed,groups=src['expected_value'](e)
    verify('exact expectation',total,Fraction(19,3))
    verify('mixed only',mixed,1)
    verify('uniform zero and all',src['expected_value']([choice(0,999,False),choice(1,7,True,'B')])[:2],
           (Fraction(7),0))
    verify('principal splits',src['expected_value']([choice(0,10),choice(1,20,False,n=610000)])[1],0)
    verify('decision month not sale month',src['expected_value']([choice(86400*30,1),
           choice(86400*31,2,False)])[1],0)
    calc=lambda rows:src['repriced'](rows,'REF')
    verify('reference attribution',calc(e)['reference_net'],10)
    verify('filtered arithmetic',calc(e)['net'],13)
    verify('positive best removal',calc(e)['without_best'],4)
    verify('negative best left intact',calc([choice(0,-5)])['without_best'],-5)
    verify('no retained fallback',calc([choice(0,-5,False)])['without_best'],None)
    verify('unknown reference',calc([choice(0,1,None)])['reason'],'history')
    verify('unresolved retained',calc([choice(0,None,r='unpriced')])['reason'],'unresolved')
    verify('unresolved skipped',calc([choice(0,None,False,r='unpriced')])['net'],0)
    verify('canceled means no sale',calc([choice(0,None,r='no_entry'),choice(1,7)])['sales'],1)
    z=[choice(i,-570001) for i in range(3)]+[choice(3,500),choice(4,100)]
    verify('standard affordable',calc(z)['sales'],5)
    failed=src['repriced'](z,'REF',True)
    verify('stress first insufficient', (failed['net'],failed['failed'],failed['sales'],failed['reason']),
           (None,3,3,'budget'))
    verify('unbudgeted arithmetic after failure',failed['arithmetic']-failed['closed_net'],600)
    v=[.01,.01,.04,.05,.1,.05,2.1,.65,.002,.6,.01,.1,.1,-.1,10.]
    picks=src['choose'](['SOLUSDT','ETHUSDT','BTCUSDT','ADAUSDT'],[v]*4,None)
    verify('alphabetical tie',picks[0],'ADAUSDT')
    verify('established names',picks[4],'BTCUSDT')
    verify('missing quorum',src['choose'](['A','B','C','D'],[v,v,v,None],None),[None]*12)
    verify('unavailable mood',picks[7],None)
    # Recover a canceled selection and ignore a signal in the sale hour.
    m=MadeUp()
    m.signals={i*3600:['REF'] for i in range(0,66,6)}
    m.edits[1]=(0.,0.,0.)
    original=dict(trades=[[21600,'REF',25200,108000,'stop',620000,0.,0,8000000],
                          [129600,'REF',133200,219600,'time',620000,0.,0,8000000]],
                  unresolved=None,audit=dict(reviews=11,signals=11,overlap=8,no_entry=1))
    daily={i*86400:(None,None,None,None,True) for i in range(3)}
    slots=src['initial_grid'](m,original,daily,0,66*3600,1)
    verify('reconstructed canceled and occupied until sale',[v[3] for v in slots],['canceled','closed','closed'])
    return checks

