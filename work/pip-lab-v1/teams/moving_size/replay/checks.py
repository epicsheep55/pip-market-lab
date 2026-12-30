"""Synthetic PIP-205 checks. Uses no market files."""
def run(code):
    labels=[]
    def test(label,got,want):
        if got!=want: raise AssertionError((label,got,want))
        labels.append(label)
    def rejects(label,func):
        try: func()
        except (KeyError,ValueError): labels.append(label)
        else: raise AssertionError(label)
    initial,ticket=code['INITIAL'],code['TICKET']
    size,cap=code['size'],code['feasible']
    fee=3100
    test('opening order sizes',(size(initial,True),size(initial,False)),(ticket,ticket))
    test('whole cent below transition',size(initial+129032,True),ticket)
    test('whole cent above transition',size(initial+129033,True),ticket+10000)
    test('drawdown cuts next size',size(initial-1,True),ticket-10000)
    test('no fixed top cap on moving size',size(60_000_000_000,True),4_650_000_000)
    test('flat cap retained',cap(60_000_000_000,4_650_000_000,fee,False),False)
    test('moving affordable above flat cap',cap(60_000_000_000,4_650_000_000,fee,True),True)
    test('reject zero stake',cap(initial,0,fee,True),False)
    limit=10*(ticket+2*fee)
    test('budget at exact cash',cap(limit,ticket,fee,False),True)
    test('budget one micro short',cap(limit-1,ticket,fee,False),False)
    test('cash carried cents after fixed fees',code['charge'](ticket,1.,'standard'),
         (ticket+fee, int(ticket*(.998**2))-fee))
    H=code['H']
    t0=code['LEFT']
    def orders(values):
        return [(t0+i*30*H,'S',t0+(i*30+1)*H,t0+(i*30+25)*H,'time',r)
                for i,r in enumerate(values)]
    book=code['execute']
    p=code['prefix']
    seq=orders([1.25,.9,1.03])
    moving,_=book(seq,True,'standard')
    flat,_=book(seq,False,'standard')
    test('moving uses prior close',moving[1][7],size(moving[0][12],True))
    test('flat unchanged',flat[1][7],ticket)
    test('moving resizes after omitted sale',book(seq,True,'standard',t0)[0][0][7],ticket)
    y=code['TWELVE']
    m=p(seq,True,'standard',y,1.)[2]
    test('omission is a new moving path',m['no_best_net']!=m['net']-m['best'],True)
    f=p(seq,False,'standard',y,1.)[2]
    test('fixed subtraction when funded',f['no_best_net'],f['net']-f['best'])
    test('earliest best tie',p(orders([1.3,1.3]),False,'standard',y,1.)[2]['best_decision'],t0)
    loss=p(orders([.95,.95]),True,'standard',y,1.)[2]
    test('no deletion when all negative',(loss['best_decision'],loss['best'],loss['no_best_net']),
         (None,0,loss['net']))
    test('settlement drawdown includes initial high',loss['draw'],-loss['net'])
    bad=orders([.01,.01,.01,1.3])
    attempts,months,d=p(bad,False,'standard',y,1.)
    test('halt on first unaffordable attempt',(len(attempts),d['first_block']),(3,bad[3][0]))
    test('blocked omits month and terminal claims',(months,d['net'],d['end'],d['no_best_net'],d['four']),
         ([],None,None,None,None))
    test('passive remains independent',isinstance(d['sol'],int),True)
    rescued=orders([1.5,.01,.01,.01,1.02])
    stats=p(rescued,False,'standard',y,1.)[2]
    test('omit can block later sale',(stats['first_block'],stats['no_best_net'],stats['no_best_n'],
         stats['no_best_block']),(None,None,3,rescued[4][0]))
    edge=code['stamp']('2025-09')
    cross=[(edge-7*H,'A',edge-6*H,edge+18*H,'time',1.2)]
    row,months,_=p(cross,True,'standard',y,1.)
    a,b=months[:2]
    test('buy captures month without sale',(a['n'],a['buys'],a['net'],a['cash_end'],a['open_cost']),
         (0,1,0,initial-ticket-fee,ticket+fee))
    test('settlement follows month of sale',(b['n'],b['buys'],b['end'],b['open_cost']),
         (1,0,row[0][12],0))
    split=seq+[(y,'S',y+H,y+25*H,'time',2.0)]
    year=p(seq,True,'standard',y,1.)[2]
    full_events,full_months,full=p(split,True,'standard',code['END'],1.)
    test('no annual reset',(full_events[-1][6],full_months[12]['opening']),(year['end'],year['end']))
    test('new best depends on prefix',(year['best_decision'],full['best_decision']),(t0,y))
    test('annual target is net',code['YEAR_TARGET'],48_000_000_000)
    synthetic={'year':dict(net=code['YEAR_TARGET'],four=11),'full':dict(net=code['YEAR_TARGET']),
               'monthly':[dict(net=0)]*16}
    mask=code['conclusions']({'flat':synthetic})['flat']
    test('annual and all months distinct',(mask['first_year_target'],mask['all_twelve_at_four']),(True,False))
    sale=code['execution']
    bars={t0+i*H:(100.,98.) for i in range(1,26)}
    bars[t0+25*H]=(110.,10.)
    test('scheduled open takes priority',sale(bars,t0),(t0+25*H,'time',1.1))
    bars[t0+H]=(100.,85.)
    test('entry stop inclusive',sale(bars,t0),(t0+H,'stop',.85))
    bars[t0+H]=(100.,89.)
    bars[t0+2*H]=(74.,70.)
    test('adverse opening',sale(bars,t0),(t0+2*H,'stop',.74))
    del bars[t0+2*H]
    rejects('missing held bar blocks execution',lambda:sale(bars,t0))
    rejects('missing intermediate benchmark',lambda:code['fixed_solana'](bars,t0+26*H))
    return labels
