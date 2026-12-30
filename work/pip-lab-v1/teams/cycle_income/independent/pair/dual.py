"""PIP-221 joint bound and specified hindsight example. All balances in millionths."""
import collections,csv,datetime,io,json,sys,unittest
from fractions import Fraction as Q
from pathlib import Path
OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(OUT.parent))
from tape import CLOCK,SCALE,INDEX,need,panel,sig,blob,check
ROOT=OUT.parent.parent
FIXED='c65d11911e966a40c5869197e3fb8ca85cf7c0b5fb49c328f4387bf43ab0cbc2'
PRIOR='c1cd2f29d5ded9ebfac897b4d4284ab9a2033911828bfbfaed737e048b19e815'
BOOK=40_000_000_000
TICKET=3_100_000_000
PAY=4_000_000_000
NAMES=('BTC','ETH','BNB')
ix={d.isoformat():j for j,d in enumerate(CLOCK)}
A,B,C,STOP=[ix[m+'-01']for m in ('2021-02','2021-04','2021-05','2022-02')]
GROUPS=(range(A,B),range(B,C),range(C,STOP))
SCHEMA={'Pair':'bp,a_num,a_den,b_num,b_den,upper_num,upper_den,excludes',
 'Schedule':'bp,month,credit,net,free,settled,marked,fail,excess',
 'SaleLimits':'bp,date,symbol,basis,credit,net,e8,excess',
 'Maxima':'bp,symbol,block,date,entry_e8,close_e8,gain_n,gain_d,tied_blocks,matched_high_days',
 'Proof':'bp,demand1,basis1,profit1,profit1_previous,demand2,basis2,profit2,profit2_previous,remaining,first_stop,lowest_settled,lowest_marked,final,strict_annual_shortage'}

def state():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(n,b):
    f=OUT/n
    need(f.parent==OUT and f.resolve()==f)
    if not f.exists():
        with f.open('xb')as u:u.write(b)
    need(blob(f)==b)
    return sig(b)
def post(n,x):return save(n,(json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode('ascii'))
def ratio(c,o,r):
    return Q(c,o)*(1-Q(r,10_000))**2
def floor(x):
    return x.numerator//x.denominator
def reach(goal,price,available):
    def net(u):return floor(u*price)-u
    need(goal>0 and price>1 and net(available)>=goal)
    left,right=0,available
    while left+1<right:
        probe=(left+right)//2
        if net(probe)>=goal:right=probe
        else:left=probe
    need(net(left)<goal<=net(right))
    need(right==(goal*(price-1).denominator+(price-1).numerator-1)//(price-1).numerator)
    return right,net(right),net(left)
def maximum(values):
    aa,bb,cc=values['BNB']
    need(0<aa<=bb<=cc)
    a,b=cc/aa,cc/bb
    need(a>=b>=1)
    # Independently evaluate contributions by deadlines, including a no-sale choice.
    weights=(a-b,b-1,Q(1))
    denominator=sum(w*n for w,n in zip(weights,[2,3,12],strict=True))
    need(denominator==9+2*a+b)
    totals={k:[v[j]*sum(weights[j:]) for j in (0,1,2)] for k,v in values.items()}
    tied={k:[i+1 for i,x in enumerate(v) if x==max(v)] for k,v in totals.items()}
    ceiling=sum(map(max,totals.values()))/denominator
    need(tied['BNB']==[1,2,3])
    return a,b,ceiling,tied

def run(p,rate,record):
    def put(n,*vals):record(n,rate,*vals)
    op={k:p[k][A].open for k in NAMES}
    series={k:[max(block,key=lambda i:p[k][i].close)for block in GROUPS]for k in NAMES}
    cp={k:[ratio(p[k][i].close,op[k],rate)for i in ns]for k,ns in series.items()}
    profits={k:[max(Q(0),TICKET*(f-1))for f in prices]for k,prices in cp.items()}
    a,b,upper,ties=maximum(profits)
    need(1 in ties['BTC'] and 3 in ties['ETH'])
    for k in NAMES:
        for j,t in enumerate(series[k]):
            gain=profits[k][j]
            d=p[k][t]
            times=sum(p[k][i].close==d.close for i in GROUPS[j])
            put('Maxima',k,j+1,CLOCK[t].isoformat(),op[k],d.close,gain.numerator,gain.denominator,
                ''.join(map(str,ties[k])),times)
    put('Pair',a.numerator,a.denominator,b.numerator,b.denominator,upper.numerator,upper.denominator,int(upper<PAY))
    btc=floor(cp['BTC'][0]*TICKET)-TICKET
    required=2*PAY-btc
    e=reach(required,cp['BNB'][0],TICKET)
    f=reach(PAY,cp['BNB'][1],TICKET-e[0])
    left=TICKET-e[0]-f[0]
    need(left>0)
    if CLOCK[series['BTC'][0]].month==3:
        need(CLOCK[series['BNB'][0]].month==2 and e[1]>=PAY)
    queue=sorted([(series['BNB'][j],'BNB',q)for j,q in enumerate((e[0],f[0],left))]
                 +[(series['BTC'][0],'BTC',TICKET),(series['ETH'][2],'ETH',TICKET)])
    holdings={k:TICKET for k in NAMES}
    def breach(k,t,amount):
        units=Q(amount*SCALE,1_000_000*op[k])*(1-Q(rate,10_000))
        return int(units*100*SCALE>p[k][t-2].volume)
    need(not any(breach(k,A,TICKET) for k in NAMES))
    need(len({(t,k)for t,k,v in queue})==5)
    realized=0
    cash=BOOK-3*TICKET
    term=0
    first=''
    lowest_settled=lowest_mark=None
    for t in range(A,STOP):
        if CLOCK[t].month==CLOCK[t+1].month:continue
        term+=1
        label=CLOCK[t].isoformat()[:7]
        gross=profit=over=0
        for i,k,amount in queue:
            if CLOCK[i].isoformat()[:7]!=label:continue
            need(amount>0 and amount<=holdings[k] and A<=i<=t)
            quote=p[k][i].close
            value=floor(ratio(quote,op[k],rate)*amount)
            xp=breach(k,i,amount)
            put('SaleLimits',CLOCK[i].isoformat(),k,amount,value,value-amount,quote,xp)
            holdings[k]-=amount
            gross+=value
            profit+=value-amount
            over+=xp
        realized+=profit
        cash+=gross-PAY
        capital=BOOK+realized-PAY*term
        need(capital==cash+sum(holdings.values()))
        market=cash+sum(floor(v*ratio(p[k][t].close,op[k],rate)) for k,v in holdings.items())
        lowest_settled=capital if lowest_settled is None else min(lowest_settled,capital)
        lowest_mark=market if lowest_mark is None else min(lowest_mark,market)
        fail=int(bool(over or cash<0 or capital<BOOK or market<BOOK))
        if fail and not first:first=label
        put('Schedule',label,gross,profit,cash,capital,market,fail,over)
    need(term==12 and sum(holdings.values())==0 and market==capital==cash)
    need(bool(first) or upper>=PAY)
    put('Proof',required,*e,PAY,*f,left,first,lowest_settled,lowest_mark,capital,BOOK-capital)

class Cases(unittest.TestCase):
    def test_round(self):
        for goal in (1,500,1001):
            for p in (Q(1001,1000),Q(3,2),Q(4,1)):
                n,v,prev=reach(goal,p,TICKET)
                self.assertTrue(prev<goal<=v)
                self.assertTrue((n-1)*p-(n-1)<goal<=n*p-n)
        with self.assertRaises(ValueError):reach(100,Q(2),99)
    def test_equal(self):
        g={k:[Q(6)]*3 for k in NAMES}
        a,b,bound,ties=maximum(g)
        self.assertEqual((a,b,bound),(1,1,Q(3,2)))
        self.assertEqual(ties['BTC'],[1,2,3])
    def test_many(self):
        import itertools
        for point in itertools.product(range(3),repeat=3):
            v={'BTC':list(map(Q,point)),'ETH':list(reversed(list(map(Q,point)))),'BNB':[Q(1),Q(2),Q(4)]}
            a,b,bound,ties=maximum(v)
            self.assertTrue(a>=b>=1)
            for choices in itertools.product(range(3),repeat=3):
                realized=[sum(v[k][choice] for k,choice in zip(NAMES,choices) if choice<=j)for j in range(3)]
                pay=min(g/Q(n)for g,n in zip(realized,[2,3,12]))
                self.assertLessEqual(pay,bound)
def freeze():
    check(ROOT/'PairPlan.md',FIXED)
    check(OUT.parent/'example'/'Receipt.json',PRIOR)
    origin=json.loads(check(OUT.parent/'Seal.json','0107638deab5dac513af7c8528b695c1e6d53b520f73c6c8cdbb7146357c42de'))
    check(OUT.parent/'tape.py',origin['frozen']['files']['tape.py'])
    tests=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Cases))
    need(tests.wasSuccessful() and tests.testsRun==3)
    return dict(archive=INDEX,prior=PRIOR,plan=FIXED,independent=sig(blob(OUT/'Design.md')),script=sig(blob(OUT/'dual.py')),tests=3)
def score(d,redo):
    need(json.loads(check(OUT/'Seal.json',d))['method']==freeze())
    if not redo:
        need(not (OUT/'Started.json').exists())
        post('Started.json',dict(at=state(),seal=d))
    need(json.loads(blob(OUT/'Started.json'))['seal']==d)
    p=panel()
    out={k:io.StringIO(newline='')for k in SCHEMA}
    writers={k:csv.writer(f,lineterminator='\n')for k,f in out.items()}
    def record(k,*r):
        need(len(r)==len(SCHEMA[k].split(',')))
        writers[k].writerow(r)
    for k,s in SCHEMA.items():record(k,*s.split(','))
    for fee in (0,20,50):run(p,fee,record)
    hashes={}
    for k,f in out.items():
        if redo:need((OUT/(k+'.csv')).is_file())
        hashes[k+'.csv']=save(k+'.csv',f.getvalue().encode('ascii'))
    data=dict(start=sig(blob(OUT/'Started.json')),seal=d,outputs=hashes)
    if not redo:print('scored',post('Receipt.json',dict(at=state(),data=data)))
    need(json.loads(blob(OUT/'Receipt.json'))['data']==data)
    print(hashes)

if __name__=='__main__':
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__)
    if sys.argv[1:]==['seal']:
        need(not (OUT/'Seal.json').exists())
        print('frozen',post('Seal.json',dict(method=freeze(),at=state())))
    else:
        need(sys.argv[1] in ('score','repeat'))
        score(sys.argv[2],sys.argv[1]=='repeat')
