"""Independent perfect-seller necessary condition for an unchanging basket."""
from __future__ import annotations
import csv,datetime,itertools,io,json,sys,unittest
from fractions import Fraction as Q
from pathlib import Path
THIS=Path(__file__).resolve().parent
sys.path.insert(0,str(THIS.parent))
from tape import CLOCK,SCALE,panel,blob,sig,check,need,INDEX,Day
from journal import windows
PLAN='64b50912bcbfaa962709f5f6d8664aa5106c679fb82f3b21c135d91ca1f8cbf3'
PIN='0107638deab5dac513af7c8528b695c1e6d53b520f73c6c8cdbb7146357c42de'
NAMES=('BTC','ETH','BNB')
START=40_000_000_000
LOT=3_100_000_000
REQUIRED=4_000_000_000
OUTPUTS={
    'Checkpoints':'period,month,k,required,upper,gap,deficit',
    'Starts':'period,first,months,first_failure,through12,through_all,terminal_high',
    'Inputs':'period,month,coin,first,open_e8,day_of_high,high_e8,gain_n,gain_d',
    'Exact':'period,month,combined_gain_n,combined_gain_d'
}

def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(name,b):
    path=THIS/name
    need(path.parent==THIS and path.resolve()==path)
    if not path.exists():
        with path.open('xb')as out:out.write(b)
    need(b==blob(path))
    return sig(b)
def doc(name,r):
    return save(name,(json.dumps(r,sort_keys=True,separators=(',',':'))+'\n').encode('ascii'))
def gain(buy,high):
    need(high>=buy>0)
    return Q(LOT*(high-buy),buy)
def measure(earned,month_count):
    exact=sum(earned)
    amount=REQUIRED*month_count
    upper=int(exact)
    missing=int(exact<amount)
    need(upper>=0 and missing==int(upper<amount))
    return exact,amount,upper,amount-upper,missing
def envelope(entry,table,start,end):
    maxima={name:(0,None) for name in NAMES}
    k=0
    for i in range(entry,end):
        for name in NAMES:
            hi=table[name][i].high
            if hi>maxima[name][0]:
                maxima[name]=(hi,i)
        if i+1<end and CLOCK[i].month==CLOCK[i+1].month:
            continue
        k+=1
        out={}
        for name in NAMES:
            value=table[name][entry].open
            high,when=maxima[name]
            need(start<=entry<=when<=i<end)
            out[name]=(value,high,when,gain(value,high))
        yield i,k,out,measure((z[-1] for z in out.values()),k)
def evaluate(tape,period,span,rows):
    a,b=span
    entry=a+(-CLOCK[a].weekday())%7
    first=CLOCK[entry].isoformat()
    need(CLOCK[entry].weekday()==0 and entry<b and CLOCK[a].month==CLOCK[entry].month)
    failed=''
    signed=0
    through12=True
    prior=0
    for end,n,marks,test in envelope(entry,tape,a,b):
        label=CLOCK[end].isoformat()[:7]
        exact,demand,ceiling,gap,short=test
        need(prior<=exact and n==signed+1)
        signed=n
        prior=exact
        if short and not failed:
            failed=label
        if short and n<=12:through12=False
        rows['Checkpoints'].append((period,label,n,demand,ceiling,gap,short))
        rows['Exact'].append((period,label,exact.numerator,exact.denominator))
        for name,(buy,high,day,profit) in marks.items():
            rows['Inputs'].append((period,label,name,first,buy,CLOCK[day].isoformat(),high,profit.numerator,profit.denominator))
    need(signed>=12)
    rows['Starts'].append((period,first,signed,failed,int(through12),int(not failed),int(prior)))

class Bounds(unittest.TestCase):
    def test_units(self):
        self.assertEqual(START-3*LOT,30_700_000_000)
        self.assertEqual(gain(31,71),REQUIRED)
        self.assertEqual(measure([gain(31,71),gain(11,11),gain(12,12)],1)[-1],0)
        self.assertEqual(measure([gain(31,71)-Q(1,10)],1)[-2:],(1,1))
        self.assertEqual(measure([gain(31,71)+Q(1,10)],1)[-2:],(0,0))
    def test_floor_combined_only(self):
        terms=[gain(3,4)]*3
        self.assertLess(sum(int(x) for x in terms),LOT)
        self.assertEqual(measure(terms,1)[2],LOT)
    def test_no_future_high(self):
        a,b=windows()['2020-01']
        first=a+5
        flat=Day(31,31,31,31,SCALE,1)
        table={n:[flat]*b for n in NAMES}
        table['BTC'][a]=flat._replace(high=5000)
        table['ETH'][first]=flat._replace(high=33)
        table['ETH'][first+1]=flat._replace(high=33)
        table['BTC'][first+25]=flat._replace(high=37)
        table['BTC'][first+26]=flat._replace(high=99)
        records=list(envelope(first,table,a,b))
        self.assertEqual(len(records),12)
        self.assertEqual(CLOCK[records[0][0]].isoformat(),'2020-01-31')
        self.assertEqual(records[0][2]['ETH'][2],first)
        self.assertEqual(records[0][2]['BTC'][1],37)
        self.assertEqual(records[1][2]['BTC'][1],99)
        self.assertTrue(records[0][3][-1])
    def test_fractional_sellers(self):
        for highs in itertools.product((1,2,4),repeat=3):
            bound=gain(1,max(highs))
            for op in itertools.product(range(4),repeat=3):
                if sum(op)>3:continue
                sold=Q(sum(v*x for v,x in zip(highs,op)),3)
                left=Q(3-sum(op),3)
                for mark in (1,highs[-1]):
                    self.assertLessEqual(LOT*(sold+mark*left-1),bound)
    def test_disjoint_peaks(self):
        highs=[(1,2,1),(1,1,2),(2,1,1)]
        upper=sum(gain(1,max(h)) for h in highs)
        realized=[sum(gain(1,h[t]) for h in highs) for t in range(3)]
        self.assertGreater(upper,max(realized))
        self.assertEqual(upper,3*LOT)

def sealed():
    check(THIS/'Plan.md',PLAN)
    lock=json.loads(check(THIS.parent/'Seal.json',PIN))['frozen']
    for key in ('journal.py','tape.py'):
        check(THIS.parent/key,lock['files'][key])
    check(THIS.parent.parent/'Plan.md',lock['plan']['Plan.md'])
    t=unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromTestCase(Bounds))
    need(t.testsRun==5 and t.wasSuccessful())
    return dict(archive=INDEX,code=sig(blob(THIS/'ceiling.py')),scope=PLAN,reader=PIN,tests=t.testsRun)

def run(pin,redo):
    need(json.loads(check(THIS/'Seal.json',pin))['scope']==sealed())
    if not redo:
        need(not (THIS/'Started.json').exists())
        doc('Started.json',dict(seal=pin,at=now()))
    need(json.loads(blob(THIS/'Started.json'))['seal']==pin)
    tape=panel()
    rows={k:[]for k in OUTPUTS}
    for name,period in windows().items():
        evaluate(tape,name,period,rows)
    need(len(rows['Starts'])==75 and len(rows['Checkpoints'])==1030==len(rows['Exact']) and len(rows['Inputs'])==3090)
    pins={}
    for k,header in OUTPUTS.items():
        stream=io.StringIO(newline='')
        writer=csv.writer(stream,lineterminator='\n')
        writer.writerow(header.split(','))
        writer.writerows(rows[k])
        name=k+'.csv'
        if redo:need((THIS/name).is_file())
        pins[name]=save(name,stream.getvalue().encode('ascii'))
    record=dict(start=sig(blob(THIS/'Started.json')),seal=pin,files=pins)
    if not redo:print('score',doc('Receipt.json',dict(at=now(),record=record)))
    need(json.loads(blob(THIS/'Receipt.json'))['record']==record)
    print('checked',pins)

if __name__=='__main__':
    need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and __debug__)
    if sys.argv[1:]==['seal']:
        need(not (THIS/'Seal.json').exists())
        print('seal',doc('Seal.json',dict(scope=sealed(),at=now())))
    else:
        need(sys.argv[1] in ('score','repeat'))
        run(sys.argv[2],sys.argv[1]=='repeat')
