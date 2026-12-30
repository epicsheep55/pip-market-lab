"""Synthetic indexing, vote, price, funding, carry, and parser boundary tests."""
import io,zipfile
def run(method):
    labels=[]
    def equal(name,value,wanted):
        if value!=wanted: raise AssertionError((name,value,wanted))
        labels.append(name)
    def reject(name,operation):
        try: operation()
        except (ValueError,UnicodeError,KeyError,zipfile.BadZipFile):
            labels.append(name)
        else: raise AssertionError(name)
    H=3600
    rank=method['rank']
    momentum=(.1,.2,.9,1.)
    weak=(-.1,-.3,.39,-1.76)
    plain=(-.1,-.3,.4,-1.75)
    equal('quorum below four',rank(dict(A=momentum,B=momentum,C=momentum,D=None)),(3,3,None))
    equal('strict positive six hours',rank(dict(A=(0.,.2,.1,-3.),B=momentum,C=momentum,D=plain)),(4,3,'B'))
    equal('strict tie priority',rank(dict(B=momentum,A=momentum,C=momentum,D=plain,E=plain)),(5,3,'A'))
    equal('intermediate abstains',rank(dict(A=momentum,B=momentum,C=weak,D=weak)),(4,2,None))
    equal('low branch exactly forty',rank(dict(A=momentum,B=momentum,C=weak,D=plain,E=plain)),(5,2,'C'))
    equal('strict z and RSI',rank(dict(A=(0.,-.1,.3,-1.75),B=(0.,0.,.4,-3.),C=plain,D=plain)),(4,0,None))
    flat=(100.,101.,99.,100.,1200.,6.,500.)
    features=method['measures']
    history=[flat]*168
    equal('constant returns',features(history),(0.,0.,.5,0.))
    history[0]=None
    equal('early missing history',features(history),None)
    history=[flat]*168
    history[-1]=(101.,110.,95.,106.,100.,5.,50.)
    equal('last six and day close',features(history)[:3],(106./100.-1,106./100.-1,1.))
    for j in range(1,7):
        history[-j]=(1.,1.,1.,1.,0.,0.,0.)
    equal('volume availability',features(history),None)
    def ladder():
        return {sym:{t*H:(100.+t/200,102.,99.,100.+t/200,1.,1.,.5) for t in range(-168,80)}
                for sym in method['SYMS']}
    tape=ladder()
    selected=method['calendar_path'](tape,0,60*H)
    equal('all rising two entries',[r[0] for r in selected['events']],[0,30*H])
    equal('entry one after review',selected['events'][0][2:5],[H,25*H,'time'])
    equal('busy outranks end',selected['reviews'][6][-1],'busy')
    equal('late review',method['calendar_path'](tape,0,24*H)['reviews'][0][-1],'late')
    test=method['buy_and_sell']
    s=method['SYMS'][0]
    bars={k*H:flat for k in range(30)}
    bars[25*H]=(120.,120.,10.,110.,1.,1.,1.)
    equal('sale before low',test(bars,0),(25*H,'time',1.2))
    bars[H]=(100.,101.,85.,100.,1.,1.,1.)
    equal('entry stop inclusive',test(bars,0),(H,'stop',.85))
    bars[H]=flat
    bars[8*H]=(70.,80.,60.,78.,1.,1.,1.)
    equal('adverse opening',test(bars,0),(8*H,'stop',.7))
    del bars[8*H]
    equal('missing carried mark',test(bars,0),(8*H,'held_missing',None))
    bars[8*H]=flat
    del bars[25*H]
    equal('missing exit',test(bars,0),(25*H,'exit_missing',None))
    del bars[H]
    equal('missing entry',test(bars,0),(H,'no_entry',None))
    tape=ladder()
    del tape[s][6*H]
    result=method['calendar_path'](tape,0,60*H)
    equal('same hour precedes gap discovery',[r[-1] for r in result['reviews'][:3]],['ordered','busy','frozen'])
    reject('missing suppresses endpoints',lambda:method['observations'](result))
    tape=ladder()
    del tape[s][H]
    result=method['calendar_path'](tape,0,60*H)
    equal('missing entry no reservation',[r[-1] for r in result['reviews'][:2]],['ordered','ordered'])
    tape=ladder()
    del tape['SOLUSDT'][7*H]
    equal('SOL interim missing',method['sol_reference'](tape,0,60*H),None)
    equal('fixed charge',method['value'](620000,1.,2000,3100),-8678)
    equal('scaled direct repricing',method['value'](3100000000,1.,2000,3100),
          int(3100000000*.998**2)-3100000000-6200)
    fund=method['fund']
    orders=[{'decision':55},{'decision':66}]
    equal('first failed budget retained',fund(orders,[-1,70],820000,6262000,626200),(None,66))
    equal('scaled cap rejection',fund(orders,[2,8],820000,40000000000,3100006200),(None,55))
    equal('earliest largest tie',method['largest']({20:3,21:3}),(20,3))
    equal('no positive group',method['largest']({20:-10,21:0}),(None,0))
    t=method['stamp']('2025-09')
    x=[dict(decision=t-7*H,entry=t-6*H,sale=t+18*H,reason='time',ratio=1.2)]
    ledger=method['path_account']('validation','small','standard',x,1.,['2025-08','2025-09'])
    one,two=ledger['monthly']
    equal('payment dates',(one['cash_end'],one['net'],one['open_cost']),(7376900,0,623100))
    equal('settlement recognition',(two['opening'],two['debits'],two['open_cost'],two['net']),
          (8000000,0,0,ledger['changes'][0]))
    equal('omit highest month and sale',(ledger['no_month_end'],ledger['no_sale_end']),(8000000,8000000))
    # Binary64 arithmetic is tested at a monthly threshold by constructing an exact ledger change.
    x[0]['ratio']=float(880000+3100*2-180000)/620000/(.998**2)
    net=method['value'](620000,x[0]['ratio'],2000,3100)
    if net<80000:
        x[0]['ratio']+=1e-12
    ledger=method['path_account']('validation','small','standard',x,1.,['2025-08','2025-09'])
    equal('strict 1 percent comparison',(ledger['account']['above_one'],ledger['account']['net']),(0,80000))

    def archive(mode):
        output=io.BytesIO()
        start=method['stamp']('2026-07')*1000000
        rows=[]
        for i in range(744):
            at=start+i*3600*1000000
            current=[at,10,11,9,10,10,at+3600*1000000-1,100,3,1,10,0]
            if i==6:
                if mode=='duplicate': current[0]-=3600*1000000
                if mode=='millisecond': current[0]//=1000
                if mode=='inactive':
                    for k in (5,7,8,9,10): current[k]=0
                if mode=='nonfinite': current[2]='nan'
                if mode=='omitted': continue
            rows.append(','.join(map(str,current)))
        name='BNBUSDT-1h-2026-07'
        with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr(name+'.csv','\n'.join(rows)+'\n')
            if mode=='extra': z.writestr('extra.csv','bad')
        data=output.getvalue()
        checksum=method['sha'](data)+('  other' if mode=='wrong' else '  '+name+'.zip')
        return method['parse_zip']('BNBUSDT','2026-07',data,checksum.encode('ascii'))
    equal('complete synthetic archive',len(archive('good')),744)
    for condition in ('duplicate','millisecond','inactive','nonfinite','omitted','extra','wrong'):
        reject('reject '+condition,lambda:archive(condition))
    return labels
