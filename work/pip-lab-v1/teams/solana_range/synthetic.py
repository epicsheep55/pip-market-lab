"""In-memory controls only. --seal records the pre-source method and successful checks."""
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
import run
import engine as e

H=e.H
J,Y,R=e.NAMES
STD,FREE,OLD,HIGH=(e.CASES[k] for k in ('standard','free','existing','stress'))
FLAT=e.Bar(100,100,100,100)
U=e.MICRO


def path(events,edits=(),terms=STD,period=120,roster=e.NAMES,rule='recovery'):
    bars={n:dict.fromkeys(range(0,period*H,H),FLAT) for n in e.NAMES}
    for n,h,b in edits:
        if b is None:
            bars[n].pop(h*H)
        else:
            bars[n][h*H]=b
    onsets={h*H:{n:'recovery' if n in events.get(h,()) else 'neutral'
                   for n in e.NAMES} for h in range(0,period,6)}
    return e.account(bars,onsets,0,period*H,terms,roster,rule)


def tick(x):
    return e.Bar(x,x,x,x)


def calendar_input():
    assert e.WARM==1709251200 and e.END==1796083200
    assert (e.SPLIT-e.BEGIN)//H==(e.END-e.SPLIT)//H==11688
    head=b'symbol,utc,open,high,low,close\n'
    row=b'JUPUSDT,1709251200,1,2,0.00000001,1.001\n'
    final=b'RAYUSDT,1796079600,1,1,1,1\n'
    obs=run.parse(head+row+final)
    assert obs[J]=={e.WARM:e.Bar(10**8,2*10**8,1,100100000)} and obs[Y]=={}
    assert list(obs[R])==[e.END-H]
    faults=[row+row,final+row,row.replace(b'JUP',b'JPY'),row.replace(b'1,2,',b'3,2,'),
            row.replace(b'1,2,',b'1e0,2,'),row.replace(b'1,2,',b'0,2,'),
            row.replace(b'.001',b'.123456789'),row.replace(b'51200',b'51201'),
            row.replace(b'51200',b'47600'),final.replace(b'6079600',b'6083200'),
            row.replace(b'\n',b'\r\n'),row[:-1],row+b'\n',row+b'\x80\n',b',\n']
    for bad in faults:
        try:
            run.parse(head+bad)
        except ValueError:
            continue
        raise AssertionError('invalid hourly input accepted')
    return dict(rejected=len(faults),sparse_rows=2)


def triggers():
    tape=dict.fromkeys(range(-25*H,-H,H),e.Bar(100,110,90,100))
    samples=[(89,89,'neutral'),(89,90,'neutral'),(90,100,'neutral'),(89,91,'recovery'),
             (89,110,'recovery'),(89,111,'continuation'),(95,111,'continuation')]
    for low,close,expect in samples:
        tape[-H]=e.Bar(100,120,low,close)
        assert e.signal(tape,0)==expect
        tape[0]=tick(1)
        tape[H]=tick(999)
        tape[-26*H]=tick(9999)
        assert e.signal(tape,0)==expect
        scaled={t:e.Bar(*(x*17 for x in b)) for t,b in tape.items()}
        assert e.signal(scaled,0)==expect
    for mark in range(-25*H,0,H):
        assert e.signal({k:b for k,b in tape.items() if k!=mark},0)=='missing'
    tape[-25*H]=tick(111)
    assert e.signal(tape,0)=='neutral'
    return dict(boundaries=len(samples),single_bar_exclusions=25)


def funding():
    assert e.FEE==306450000 and e.SETUP==4624177275 and e.P==62000000000
    for terms,flat in ((STD,613815),(HIGH,601539),(OLD,613815),(FREE,620000)):
        assert e.gross(100,100,terms)==flat*U
        for fresh in (False,True):
            deposit,debit,failed=e.eligibility(terms,fresh,e.START)
            assert not failed and debit==e.P+terms.fee+deposit
            assert not e.eligibility(terms,fresh,10*debit)[2]
            assert e.eligibility(terms,fresh,10*debit-1)[2]==('equity',)
    assert 'cap' not in e.eligibility(e.Terms(0,0,e.CAP-e.P),True,e.START)[2]
    assert 'cap' in e.eligibility(e.Terms(0,0,e.CAP-e.P+1),True,e.START)[2]
    assert 'available' in e.eligibility(STD,True,1)[2]
    assert 'floor95' not in e.eligibility(e.Terms(0,e.P//40,0),True,e.START)[2]
    assert 'floor95' in e.eligibility(e.Terms(0,e.P//40+1,0),True,e.START)[2]
    assert e.eligibility(e.Terms(0,6400*U,73600*U),True,e.START)[2]==('mark85',)
    assert not e.eligibility(e.Terms(0,6400*U,73600*U-1),True,e.START)[2]
    return dict(first=66930627275,repeat=62306450000)


def clock():
    both={0:(J,Y),6:(R,),54:(R,)}
    a=path(both,[(J,0,None)])
    assert [(v['decision']//H,v['entry']//H,v['exit']//H) for v in a['trades']]==[(0,1,49),(54,55,103)]
    assert a['duration_hours']==96 and a['deposits']==2*e.SETUP
    assert a['contested_choices']==1 and a['trades'][0]['symbol']==J
    b=path({0:(J,Y),54:(J,)},[(J,1,None)])
    assert b['bought']==1 and b['trades'][0]['decision']==54*H and b['deposits']==e.SETUP
    assert b['funding_gates']==dict(tested=2,passed=2,blocked=0,missing_fill=1)
    assert path(both,roster=(Y,R))['trades'][0]['symbol']==Y
    assert path({0:(J,)},period=49)['decisions']['late']==9
    assert path({0:(J,)},period=50)['duration_hours']==48
    for t,expected in ((4,2),(5,1)):
        book=path({0:(J,),6:(Y,)},[(J,t,e.Bar(100,100,80,100))])
        assert book['sold']==expected and book['trades'][0]['exit']==(t+1)*H
    return dict(fill_delay=1,max_hours=48,sale_at_decision_occupies=True)


def stop():
    witness=[]
    for terms,threshold in ((STD,571974),(OLD,532669),(FREE,527000)):
        opened=6138155 if terms!=FREE else 6200000
        for g,dur in ((threshold,1),(threshold+1,48)):
            book=path({0:(J,)},[(J,1,e.Bar(opened,opened,10*g,opened))]+
                      [(J,h,tick(opened)) for h in range(2,50)],terms)
            assert e.gross(opened,10*g,terms)==g*U
            assert book['duration_hours']==dur and book['stops']==(dur==1)
    for opened,net in ((105,-11993777275),(80,-18131877275)):
        a=path({0:(J,)},[(J,1,e.Bar(100,101,90,100)),(J,2,tick(opened))])
        assert a['net']==net and a['gaps_below_low']==(opened<90)
        assert a['trades'][0]['exit_price']==min(opened,90)
        assert 100*(-net)>15*a['trades'][0]['debit']
        witness.append(net)
    last=path({0:(J,)},[(J,48,tick(90)),(J,49,tick(120))])
    assert last['duration_hours']==48 and last['stops']==1 and last['net']==witness[0]
    expiry=path({0:(J,)},[(J,49,e.Bar(110,130,1,110))])
    assert expiry['stops']==0 and expiry['trades'][0]['exit_price']==110
    return dict(adverse_net=witness)


def unavailable():
    for edits,reason in (([(J,6,None)],'held_missing'), ([(J,49,None)],'exit_missing'),
                         ([(J,1,e.Bar(100,100,80,100)),(J,2,None)],'exit_missing')):
        a=path({0:(J,),54:(Y,)},edits)
        assert a['bought']==1 and a['sold']==a['duration_hours']==a['stops']==0
        assert a['trades'][0]['reason']==reason and a['decisions']['frozen']>0
        assert a['fees']==e.FEE and a['cash']==e.START-e.P-e.FEE-e.SETUP
        assert a['closing'] is a['net'] is a['without_best'] is a['without_best_gross'] is None
        if reason=='held_missing':
            assert a['decisions']['occupied']==1
    for t,reason in ((1,'entry_missing'),(30,'unresolved'),(119,'unresolved')):
        a=path({},[(J,t,None)],roster=(J,),rule='passive')
        assert a['status']==reason and a['bought']==int(t>1) and a['closing'] is None
    passive=path({},[(J,3,tick(1))],roster=(J,),rule='passive')
    assert passive['stops']==0 and passive['duration_hours']==118
    return dict(active=3,passive=3)


def depletion():
    events={54*i:(Y,) for i in range(141)}
    a=path(events,period=54*141)
    assert a['sold']==140 and a['cash']==622979822725 and a['deposits']==e.SETUP
    assert a['gate_failures']['equity']==1 and a['enough_sales']
    events={54*i:(Y,) for i in range(103)}
    events[54*103]=(J,Y)
    b=path(events,period=54*104)
    assert b['sold']==103 and b['cash']==668541622725 and b['gate_failures']['equity']==1
    assert b['by_asset'][J]['bought']==0 and b['decisions']['selected']==104
    events[54*103]=(Y,)
    c=path(events,period=54*104)
    assert c['sold']==104
    return dict(flat_first_blocked=141,rejected_new_cash=b['cash'])


def matrix():
    bars={s:dict.fromkeys(range(e.BEGIN-25*H,e.END,H),FLAT) for s in e.NAMES}
    for d in (e.BEGIN,e.SPLIT):
        bars[J][d-2*H]=e.Bar(100,100,99,100)
        bars[J][d-H]=e.Bar(100,100,98,100)
        bars[J][d+49*H]=tick(140)
    bars[Y][e.BEGIN-H]=tick(110)
    res=e.calculate(bars)
    assert len(res['accounts'])==96 and len(res['passives'])==36
    assert not res['checks']['favorable'] and not res['checks']['sales_floor']
    active=res['accounts']
    full,one,two=(active[k+'/standard/recovery/all'] for k in e.WINDOWS)
    assert full['sold']==2 and one['sold']==two['sold']==1
    assert full['net']==one['net']+two['net']+e.SETUP
    assert full['without_best']==one['net'] and full['without_best_gross']==one['net']-2*e.FEE
    assert active['continuous/standard/recovery/minus_JUPUSDT']['sold']==0
    assert active['continuous/standard/continuation/all']['sold']==1
    for k,cnt in zip(e.WINDOWS,(3896,1948,1948)):
        assert res['coverage'][k]['decision_times']==cnt
        assert active[k+'/standard/recovery/minus_JUPUSDT']['decisions']['late']==8
    fake={k:dict(net=int('/recovery/' in k),enough_sales=True,without_best=1,without_best_gross=1)
          for k in active}
    hold={k:dict(net=0) for k in res['passives']}
    assert e.criteria(fake,hold)['favorable']
    for changed,field,value in ((hold['first/stress/'+R],'net',None),(hold['continuous/standard/'+J],'net',1),
                                (fake['continuous/stress/recovery/minus_'+Y],'net',0),
                                (fake['continuous/standard/recovery/all'],'without_best_gross',0),
                                (fake['continuous/standard/recovery/all'],'enough_sales',False),
                                (fake['second/stress/continuation/all'],'net',None)):
        prev=changed[field]
        changed[field]=value
        assert not e.criteria(fake,hold)['favorable']
        changed[field]=prev
    return dict(active=96,passive=36,synthetic_result=run.digest(run.encode(res)))


def main():
    run.environment()
    assert sys.argv[1:] in ([],['--seal'])
    sealing=bool(sys.argv[1:])
    if sealing:
        pins=run.sources()
    cases=(calendar_input,triggers,funding,clock,stop,unavailable,depletion,matrix)
    checks={f.__name__:f() for f in cases}
    print(run.encode(checks).decode().strip())
    if sealing:
        assert run.sources()==pins
        receipt=dict(study='PIP-96',files=pins,reference=run.REFERENCE,synthetic=checks,
                     source_state='before release',version='Python 3.12 isolated')
        pin=run.record(run.DESIGN,run.encode(receipt))
        run.verify(pin)
        print(pin)


if __name__=='__main__':
    main()
