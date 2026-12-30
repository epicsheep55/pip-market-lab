"""Adversarial examples on invented values only."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from study import *
from tempfile import TemporaryDirectory

n=0
def check(ok,what):
    global n
    if not ok: raise AssertionError(what)
    n+=1
    print(n,what)
def rejected(fn):
    try: fn()
    except (AssertionError,ValueError): return True
    return False
pins('Transport.json')
spec=rules()
check(len(spec)==7,'seven enabled pairs and quote fees')
with TemporaryDirectory(dir=ROOT) as tmp:
    p=Path(tmp)/'synthetic.csv'
    hdr='epoch,open,high,low,close,volume,turnover\n'
    row=f'{START},9,10,8,9,2,18\n'
    for text,msg in [(hdr+'0,1,2,1,2,1,1\n','out of window'),(hdr+row+row,'duplicate'),(hdr+row.replace(str(START),str(START+1)),'shifted'),
                     (hdr+row.rstrip(),'truncated'),(hdr+row.replace(',2,18',',18'),'width'),(hdr.replace('low','LOW')+row,'bad header')]:
        p.write_bytes(text.encode())
        check(rejected(lambda: load_one(p,START,START+2*H)),msg)
    for bad in [',9,10,11,9,2,18',',0,10,8,9,2,18',',9,10,8,9,NaN,18',',9,10,8,9,2,0']:
        p.write_bytes((hdr+str(START)+bad+'\n').encode())
        out,meta=load_one(p,START,START+2*H)
        check(not out and meta['invalid']==[START] and meta['missing']==[START+H],'invalid distinguished from absent '+bad)
r=Spec(*map(M,['.01','.01','.01','1e8','.1','1e9']))
check(adjust(M('100.01'),r,10,True)==M('100.12'),'adverse tick up')
check(adjust(M('100.01'),r,10)==M('99.90'),'adverse tick down')
check(adjust(M(100),r,40,True)==M('100.40'),'stress buy tick exact')
check(cents(M('3100.0099'))==M(3100),'floor cent')
gate=buy_test(M(10),M(10000),r,0,M('100.10'))
check(gate['quantity']==M(10) and not gate['fail'] and gate['debit']==M('100.1'),'largest exact lot and 1% equality')
check(buy_test(M(10),M('9999.99'),r,0,M('100.10'))['fail']=='turnover','no shrinking above cap')
check(buy_test(M(10),M(10000),r,0,M('100.09999'))['quantity']==M('9.99'),'no extra cent for fee')
check(buy_test(M(10),M(10000),r._replace(low=M('90')),0,M('100.10'))['fail']=='stress_notional','unaffordable stress sale')
check(buy_test(M(10),M(10000),r._replace(qmin=M('10.01')),0,M('100.10'))['fail']=='base','minimum base')
check(buy_test(M(10),M(10000),r._replace(qmax=M('9.99')),0,M('100.10'))['fail']=='base','maximum base')
check(buy_test(M(10),M(10000),r._replace(high=M('99.99')),0,M('100.10'))['fail']=='notional','maximum quote')
check(pay_due(M('100'),M('50000'))==100,'payment cannot exceed free cash')
check(pay_due(M('50000'),M('50000'))==4000,'payment capped')
check(pay_due(M('39000'),M('39000'))==0,'no principal withdrawal')
check(pay_due(M('40001'),M('40000.995'))==M('.99'),'round payment down')
check(features([2]*168)==(0.,0.,0.,.5),'no spurious flat signal')
f={s:(1,1,0,.5) for s in reversed(SYMS)}
check(winner(f)=='BNB','alphabetical ties')
for s in SYMS[:3]: f[s]=(0,-1,0,.5)
check(winner(f) is None,'neutral breadth')
f={s:(0,-1,-1.75,.2) for s in SYMS}
check(winner(f) is None,'strict z')
f['SOL']=(0,-1,-2,.4)
check(winner(f) is None,'strict RSI')
f['SOL']=(0,-1,-2,.39)
check(winner(f)=='SOL','negative breadth')
def bar(p='100',lo=None,hi=None,turn='10000000'):
    return Candle(*map(M,[p,hi or p,lo or p,p,'100000',turn]))
def history():
    return {s:{t:bar(str(200+(t-START)//H)) if t<START else bar() for t in range(START-168*H,START+80*H,H)} for s in SYMS}
b=history()
check(Picker(b)(START)=='BNB','increasing histories')
b['ZEC'][START]=bar('10000')
check(Picker(b)(START)=='BNB','decision-hour spike ignored')
del b['BTC'][START-168*H]
check(Picker(b)(START)=='missing','all names require full history')
def run(b,slots=1,seq=None,bp=0):
    if seq is None: seq={0:'SOL'}
    def pick(t):
        return seq.get((t-START)//H)
    return replay(b,spec,pick,slots,bp,'retain',end=START+60*H)
b=history()
a=run(b)
s=a['sales'][0]
check(s['D']==START and s['E']==START+H and s['exit']==START+25*H,'lag and timed exit')
check(s['quantity']==M('30.969') and s['budget']==3100,'fee-inclusive $3,100')
check(s['net']==-s['fees'],'flat market loses both fees')
check(a['counts']['full']==4,'blocked slots excluded before rank')
check(a['points'][1][4]==INITIAL and a['points'][1][5]<INITIAL,'open at cost vs net mark')
b['SOL'][START+25*H]=bar('100','10')
check(run(b)['sales'][0]['reason']=='time','ignore sale-hour low for scheduled exit')
b['SOL'][START+24*H]=bar('100','85')
s=run(b)['sales'][0]
check(s['reason']=='stop' and s['sell']==85,'stop exactly on threshold')
b['SOL'][START+6*H]=bar('75')
a=run(b,seq={0:'SOL',6:'BTC',12:'XRP'})
check(a['sales'][0]['gap'] and a['sales'][0]['sell']==75,'opening gap overshoots stop')
check(len(a['sales'])==2 and a['sales'][1]['symbol']=='XRP','same-hour exit cannot free a slot')
check(a['sales'][1]['budget']<3100,'loss reduces next purchase')
b=history()
b['SOL'][START+H]=bar('100','85.05')
check(run(b,bp=10)['sales'][0]['reason']=='stop','adjusted tick-rounded stop basis')
a=run(b,slots=3,seq={0:'SOL',6:'SOL',12:'ZEC',18:'BTC',24:'XRP'})
check(a['counts']['same_name']==1 and a['counts']['full']==1 and a['peak_open']==3,'three positions and no stacking')
check(a['peak_debits']<=9300 and a['low_cash']>=30700,'concurrent commitments reserved')
b=history()
b['SOL'][START-H]=bar(turn='10000')
check(run(b)['counts']['close_turnover']==1,'D-1 turnover limit')
b=history()
b['SOL'][START]=bar(turn='10000')
check(run(b)['counts']['open_turnover']==1,'D turnover limit')
b=history()
b['SOL'][START+H]=bar(turn='10000')
check(len(run(b)['sales'])==1,'no inspection of entry-hour turnover')
b=history()
b['SOL'][START+24*H]=bar(turn='10000')
check(run(b)['sales'][0]['over'],'binding prior turnover on sale')
b=history()
del b['SOL'][START+H]
check(run(b)['counts']['missing_entry']==1,'missing entry cancels')
b=history()
del b['SOL'][START+7*H]
a=run(b,slots=3,seq={0:'SOL',12:'BTC'})
check(a['unresolved']==(START+7*H,'SOL','missing_held') and not a['sales'] and len(a['scans'])==2,'held gap freezes downstream decisions')
b=history()
del b['SOL'][START+25*H]
check(run(b)['unresolved'][0]==START+25*H,'missing sale cannot reuse a mark')
b=history()
b['SOL'][START+25*H]=bar('150')
a=run(b,seq={0:'SOL',30:'BNB'})
check(a['sales'][1]['budget']>3100,'gain increases next purchase')
check(strongest(a['sales'])==[START,'2025-08'],'largest sale and month')
dd=risk([(START+H,M(120)),(START+2*H,M(80)),(START+3*H,M(150))],START,M(100))
check(dd['drawdown']==40 and dd['peak']==150 and dd['high']==120 and dd['low']==80,'historic drawdown keeps exact peak pair')
# Synthetic cross-month account with a large win, a loss, a shared sale hour and idle periods.
flat=bar()
long={s:dict.fromkeys(range(WARM,END,H),flat) for s in SYMS}
long['SOL'][START+25*H]=bar('300')
long['BTC'][YR-H]=bar('80')
long['ETH'][YR-H]=bar('70')
long['BNB'][PRIOR+25*H]=bar('180')
def nominate(t):
    return {START:'SOL',YR-18*H:'ETH',YR-12*H:'BTC',YR-6*H:'XRP',PRIOR:'BNB'}.get(t)
active=replay(long,spec,nominate,3,10,'retain')
distributed=replay(long,spec,nominate,3,10,'pay')
check(len(active['months'])==17 and len(active['sales'])==5,'complete 16 months plus 27 days')
check(active['months'][11]['open_count']==1 and active['months'][11]['stops']==2,'one carry and simultaneous distinct exits')
check(distributed['months'][0]['paid']==4000 and distributed['months'][1]['paid']>0,'surplus stays available for following month')
check(distributed['months'][-1]['net']>0 and distributed['months'][-1]['paid']==0,'no partial-month distribution')
check(distributed['sales'][1]['budget']<active['sales'][1]['budget'],'cash paid no longer sizes next order')
passives={t:passive(long,spec,3,10,t) for t in [YR,PRIOR,END]}
check(all(p['net']<0 for p in passives.values()),'passive pays both legs')
periods=[summarize(active,passives,*p) for p in PERIODS]
check(periods[2]['net']==periods[0]['net']+periods[1]['net'],'linked monthly account identity')
check(periods[3]['average'] is None and periods[3]['target'] is None,'partial December excluded')
om=omissions(long,spec,3,10,active['sales'])
check(om['12/trade']['kept']==2 and om['12/trade']['net']<0,'recompute after removing strongest win')
check(om['16/month']['kept']==3 and om['16/month']['net']<0,'recompute after removing strongest month')
print('All',n,'synthetic checks passed')
