"""Synthetic checks only. No historical prices."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from replica import *
from dataclasses import replace

tests=[]
def check(label, ok):
    assert ok, label
    tests.append(label)
def error(label,f):
    try:
        f()
    except (ValueError,AssertionError):
        tests.append(label)
        return
    raise AssertionError(label)

rules = venue()
info = rules['SOL']
header = b'epoch,open,high,low,close,volume,turnover\n'
row = f'{ORIGIN},10,12,9,11,20,210\n'.encode()
check('valid header',parse_csv(header+row,[])[ORIGIN].op==10)
error('wrong header', lambda:parse_csv(header.replace(b'open',b'close')+row,[]))
error('duplicate', lambda:parse_csv(header+row+row,[]))
error('wrong width', lambda:parse_csv(header+row.replace(b'10,12',b'10'),[]))
error('misaligned', lambda:parse_csv(header+row.replace(str(ORIGIN).encode(),str(ORIGIN+1).encode()),[]))
error('before warmup', lambda:parse_csv(header+row.replace(str(ORIGIN).encode(),str(ORIGIN-HOUR).encode()),[]))
error('right endpoint', lambda:parse_csv(header+row.replace(str(ORIGIN).encode(),str(STOP).encode()),[]))
for label, replacement in [('range',b'13'),('nan',b'NaN'),('infinite',b'Infinity'),('zero',b'0'),('text',b'bad')]:
    invalid = []
    parsed = parse_csv(header+row.replace(b'10,12',replacement+b',12'), invalid)
    check('invalid '+label, not parsed and invalid==[ORIGIN])
check('cent floor',budget(D('40000.12')) == D(3100) and budget(D('39999.99')) == D('3099.99'))
check('no principal',distribute(D(50000),D(39999))==0)
check('cash bound',distribute(D('19.019'),D(41000))==D('19.01'))
check('surplus bound',distribute(D(42000),D('41000.119'))==D('1000.11'))
check('payment maximum',distribute(D(49000),D(49000))==4000)
check('up tick exact',ceil_step(D(100),D('.01'))==100)
check('up tick',ceil_step(D('100.001'),D('.01'))==D('100.01'))
check('down tick',bid(D('100.009'),D(0),info)==100)
check('fee inclusive', buy(D('100.10'),D(100),D(10000),info,ZERO)[0] == (D(1),D(100),D('100.1')))
check('strict turnover', buy(D('100.10'),D(100),D(9999),info,ZERO)[1]=='participation')
check('stress value',buy(D('0.1001'),D(100),D(10000),info,ZERO)[1]=='shock')
check('base floor',buy(D('0.11'),D(1000),D(10000),info,ZERO)[1]=='lot')
check('quote maximum',buy(D(1001),D(100),D(1000000),replace(info,maxquote=D(999)),ZERO)[1]=='value')
check('nomination tie',choose({n:(.1,.05,0,.5) for n in NAMES[::-1]})==NAMES)
check('flat breadth',choose({n:(0,0,0,.5) for n in NAMES})==[])
check('strict z',choose({n:(-.1,-.1,-1.75,.2) for n in NAMES})==[])
check('strict rsi',choose({n:(-.1,-.1,-2,.4) for n in NAMES})==[])
check('oversold',choose({n:(-.1,-.1,-2,.3) for n in NAMES})==NAMES)
check('too few',choose({n:(.1,.05,0,.5) for n in NAMES[:3]})==[])
check('mixed breadth',choose({n:((.1 if i<4 else 0),.1,0,.5) for i,n in enumerate(NAMES)})==[])
flat = Bar(*map(D,(100,100,100,100,100000,10000000)))
check('flat features',factors([flat]*168)==(0,0,0,.5))
def make(start=START):
    d = {k:flat for k in range(start-168*HOUR,start+56*HOUR,HOUR)}
    d[start-HOUR] = replace(flat,cl=D(101),hi=D(101))
    return {n:d.copy() for n in NAMES}
def case(data, slots=1, start=START, length=26, mode='retain', **kw):
    return trial(data,rules,slots,0,mode,begin=start,until=start+length*HOUR,**kw)
x=make()
for bars in x.values():
    bars[START]=replace(flat,cl=D(30),lo=D(30))
result=case(x)
first=result['sales'][0]
check('ignore D low and delayed entry',first[:5]==[START,'BNB',START+HOUR,START+25*HOUR,'time'])
check('two fees',first[10]==-D('.002')*first[5]*D(100))
check('no final hour entry',case(x,length=25)['sales']==[])
check('DD on settled loss',result['settled_dd']==-first[10])
x['BNB'][START+25*HOUR]=replace(flat,lo=D(1),cl=D(1))
check('exit hour close ignored',case(x)['marked_dd']==-first[10])
x['BNB'][START+24*HOUR]=replace(flat,op=D(83),lo=D(81))
stop=case(x)['sales'][0]
check('hour 23 gap',stop[3]==START+24*HOUR and stop[7]==83 and stop[4]=='stop')
x['BNB'][START+HOUR]=replace(flat,lo=D(85))
stop=case(x)['sales'][0]
check('entry hour stop',stop[3]==START+HOUR and stop[7]==85)
x=make()
x['BNB'][START-HOUR]=replace(flat,turnover=D(1),cl=D(101),hi=D(101))
check('decision prior turnover',case(x)['counts']['D_participation']==1)
x=make()
x['BNB'][START]=replace(flat,turnover=D(1))
check('entry prior turnover',case(x)['counts']['E_participation']==1)
x=make()
x['BNB'][START+24*HOUR]=replace(flat,turnover=D(1))
check('exit flag retained',case(x)['sales'][0][-1] is True)
for offset, name, expected in [(-168,'XRP','history'),(0,'BNB','entry_missing'),(1,'BNB','entry_missing')]:
    x=make()
    del x[name][START+offset*HOUR]
    result=case(x)
    check(f'missing {offset}', result['counts'][expected]==1 and result['sales']==[])
for offset in [2,25]:
    x=make()
    del x['BNB'][START+offset*HOUR]
    result=case(x)
    check(f'freeze {offset}',result['frozen']==[START+offset*HOUR,'BNB','missing'] and not result['months'] and result['carried'])
x=make()
calendar={START+6*HOUR*i:n for i,n in enumerate(NAMES[:4])}
result=case(x,slots=3,length=48,fixed=calendar)
check('three-slot maximum',len(result['sales'])==3 and result['counts']['full']==1 and result['counts']['most_held']==3)
result=case(x,slots=3,length=48,fixed={d:'BNB' for d in calendar})
check('no stacking',len(result['sales'])==1 and result['counts']['repeat']==3)
x['BNB'][START+6*HOUR]=replace(flat,lo=D(80))
dates={START:'BNB',START+6*HOUR:'BTC'}
check('same-hour full',len(case(x,slots=1,length=48,fixed=dates)['sales'])==1)
result=case(x,slots=3,length=48,fixed=dates)
check('D loss reduces E size',result['sales'][1][8] <= budget(CAPITAL+result['sales'][0][10]) < D(3100))
start=epoch('2025-08-31')
x=make(start)
x['BNB'][start+HOUR]=replace(flat,cl=D(200),hi=D(200))
x['BNB'][start+25*HOUR]=replace(flat,op=D(150),hi=D(150))
result=case(x,start=start,mode='pay')
check('carry excludes unrealized from pay',result['months'][0][4]==0 and result['months'][0][2]<40000 and result['months'][0][1]==40000)
check('no partial pay',result['months'][1][4]==0 and result['months'][1][3]>0)
start=epoch('2025-08-30')
x=make(start)
x['BNB'][start+25*HOUR]=replace(flat,op=D(150),hi=D(150))
result=case(x,start=start,length=48,mode='pay')
m=result['months'][0]
check('net payout floor',m[4]==floor_step(m[3],D('.01')) and m[1]>=40000 and m[1]<D('40000.01'))
check('payout excluded from economic DD',result['settled_dd']==0)
print(len(tests), 'synthetic checks passed', save('Tests.json',dict(checks=tests, count=len(tests))))
