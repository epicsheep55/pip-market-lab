"""Offline invented data only. No current listings or history are required."""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from contextlib import redirect_stdout
from datetime import date
from decimal import Decimal as D, localcontext
from hashlib import sha256
from io import StringIO
from json import loads
import unittest
from calendar_check.sessions import sessions
from source import PRECISION, SECTORS, fmt, input_path, load, parse, session_date
from scanner import scan, signal
from replay import GOAL, START, COSTS, intervals, ledger, score
from daily import run

DATES=sessions(date(2020,1,2),date(2024,10,17))
NAMES=tuple(sorted(('NVDA','SPY')+SECTORS))
FAKE='fixtures/preview.csv'

def digest(b):
    return sha256(b).hexdigest()

def raw(days=DATES,tickers=NAMES,v=lambda i,k:i+100):
    return ('Date,'+','.join(tickers)+'\n'+''.join(
        str(d)+','+','.join(str(v(i,k)) for k in tickers)+'\n'
        for i,d in enumerate(days))).encode('ascii')

def read(data,day=DATES[-1]):
    return parse(data,digest(data),day)

def window(n=253,f=lambda i,k:i+1):
    return read(raw(DATES[:n],v=f),DATES[n-1])

class Parser(unittest.TestCase):
    def test_cli(self):
        pin=digest((HERE/FAKE).read_bytes())
        for cmd in ('scan','test'):
            with redirect_stdout(StringIO()) as f:
                self.assertEqual(run([cmd,'--file',FAKE,'--sha256',pin,'--as-of','2024-01-04']),0)
                doc=loads(f.getvalue())
            self.assertEqual(doc['session_count'],3)
            if cmd=='scan':
                self.assertEqual(doc['coverage']['fully_scanned'],0)
                self.assertEqual(doc['market']['status'],'withheld')
            else:
                self.assertFalse(doc['months'])
                self.assertEqual(doc['assessment']['simulation_check'],'failed')
            with redirect_stdout(StringIO()) as f:
                self.assertEqual(run([cmd,'--file',FAKE,'--sha256','0'*64,'--as-of','2024-01-04']),2)
                self.assertEqual(loads(f.getvalue())['status'],'withheld')
    def test_local_only(self):
        self.assertEqual(input_path(FAKE), HERE/FAKE)
        self.assertEqual(input_path(str(HERE/FAKE)), HERE/FAKE)
        for bad in ('x.txt','fixtures/../../daily.py','//host/path/a.csv','../../other.csv',
                    'https://invalid.org/a.csv','fixtures/preview.csv:stream.csv','fixtures/preview.csv/../preview.csv'):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                input_path(bad)
    def test_digest_bound(self):
        b=raw(DATES[:10])
        for pin in (digest(b).upper(), digest(b+b' '), '0', '0'*64, None):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                parse(b,pin,DATES[3])
    def test_dates(self):
        for bad in ('2024-1-2','20240102','2024-02-30','2024-01-02T00Z','2024-W01-2','2024-01-02 ',None):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                session_date(bad)
        for ds in ((DATES[0],DATES[2]),(DATES[0],DATES[0]),(),(DATES[2],DATES[1]),
                   (date(2024,12,25),), (date(2024,1,6),)):
            with self.subTest(ds=ds),self.assertRaises(ValueError):
                read(raw(ds),ds[0] if ds else DATES[0])
        with self.assertRaises(ValueError):
            read(raw(DATES[:10]),DATES[10])
    def test_header(self):
        for syms in (('SPY','AAA'),('SPY','SPY'),('ZZZ',),('SPY','','XLC'),('spy','SPY'),
                     ('SPY','^VIX'), ('=1','SPY')):
            with self.subTest(syms=syms),self.assertRaises(ValueError):
                read(raw(DATES[:2],syms),DATES[0])
    def test_numeric(self):
        for val in ('NaN','Inf','-0','0','0.0','-1','10_0',' 1','1e300','1e-13','1000000000001','1..0', '', '1' * 53):
            with self.subTest(val=val), self.assertRaises(ValueError):
                read(raw(DATES[:2], v=lambda i,k:val),DATES[0])
        for val in ('1','1.0','1E+1','1e-12','1e12','0001'):
            self.assertEqual(window(2,lambda i,k:val).prices['SPY'][0],D(val))
    def test_record_shape(self):
        b=raw(DATES[:2],('SPY',))
        for corrupted in (b+b'\n', b.replace(b'Date',b'date'), b+b'\xff', b.replace(b',100',b',100,3'),
                          b.replace(b',101',b''), b.replace(b'\n',b'\r')):
            with self.assertRaises(ValueError):
                read(corrupted,DATES[0])
        a=read(b,DATES[0])
        c=read(b.replace(b'\n',b'\r\n'),DATES[0])
        self.assertEqual(a.prefix_digest,c.prefix_digest)
        self.assertNotEqual(a.digest,c.digest)
    def test_no_future_data(self):
        a=read(raw(DATES[:500]),DATES[499])
        b=read(raw(v=lambda i,k:(100+i if i<500 else (1 if i%2 else 900000))),DATES[499])
        self.assertNotEqual(a.digest,b.digest)
        self.assertEqual(a.prefix_digest,b.prefix_digest)
        self.assertEqual(a.prices,b.prices)
        for report in (scan,score):
            x=report(a)
            y=report(b)
            del x['source_sha256'], y['source_sha256']
            self.assertEqual(x,y)

class Measures(unittest.TestCase):
    def test_need_253(self):
        for n in (1,21,22,63,64,199,200,251,252,253):
            q=scan(window(n))
            first=q['instruments'][0]
            for k in (21,63,252):
                self.assertEqual(first[f'return_{k}_pct'] is None,n<=k)
            self.assertEqual(first['sma_200'] is None,n<200)
            self.assertEqual(first['drawdown_252_pct'] is None,n<252)
            self.assertEqual(q['market']['status']=='withheld',n<253)
            self.assertEqual(q['coverage']['fully_scanned'],len(NAMES) if n==253 else 0)
    def test_same_return(self):
        x=scan(window(f=lambda i,k:(3 if k=='NVDA' else 1)*(i+1)))
        self.assertEqual(x['market']['status'],'matched')
        self.assertEqual(x['market']['sectors_above_200'],9)
        self.assertEqual(x['breadth']['ahead_of_spy_63'],{'matched':0,'eligible':10})
        nv=x['instruments'][0]
        self.assertEqual(nv['ticker'],'NVDA')
        self.assertEqual(nv['sma_200'],fmt(D('460.5')))
        self.assertEqual(nv['return_252_pct'],fmt(D('25200')))
        self.assertEqual(nv['return_63_pct'],fmt(D('6300')/190))
        self.assertEqual(nv['drawdown_252_pct'],fmt(D(0)))
    def test_falling(self):
        x=scan(window(f=lambda i,k:253-i))
        self.assertEqual(x['market']['status'],'cash')
        self.assertEqual(x['instruments'][0]['drawdown_252_pct'],fmt(D(-25100)/252))
        self.assertFalse(x['instruments'][0]['above_sma_200'])
    def test_ties(self):
        x=scan(window(f=lambda i,k:1))
        self.assertFalse(x['market']['spy_above_200'])
        self.assertEqual(x['market']['status'],'cash')
        self.assertEqual(x['market']['sectors_above_200'],0)
        self.assertEqual(x['breadth']['positive_63']['matched'],0)
    def test_sector_threshold(self):
        for n in (0,4,5,9):
            for spy in (False,True):
                leaders=SECTORS[:n]+(('SPY',) if spy else ())
                q=scan(window(f=lambda i,k:1+i*(k in leaders)))
                self.assertEqual(q['market']['status'],'matched' if n>=5 and spy else 'cash')
    def test_sector_missing(self):
        a=read(raw(tickers=NAMES[:-1]))
        self.assertEqual(scan(a)['market']['status'],'withheld')
        out=score(a)
        self.assertNotIn('breadth',out['summaries']['standard'])
        self.assertIn('trend',out['summaries']['standard'])
        self.assertTrue(out['coverage']['missing_sectors'])
    def test_precision(self):
        a=window(f=lambda i,k:'1.000000000000000000000000000000001' if k=='NVDA' and i==252 else 1)
        x=scan(a)
        self.assertEqual(x['breadth']['ahead_of_spy_63']['matched'],1)
        self.assertTrue(x['instruments'][0]['above_sma_200'])

class History(unittest.TestCase):
    def test_calendar(self):
        a=read(raw())
        q=score(a)
        first=q['decisions'][0]
        self.assertEqual(first['signal_date'],'2021-01-28')
        self.assertEqual(first['start'],'2021-01-29')
        self.assertEqual(first['end'],'2021-02-26')
        self.assertEqual(q['decisions'][-1]['end'],'2024-09-30')
        self.assertEqual(q['coverage']['incomplete']['through'],'2024-10-17')
        self.assertFalse(q['coverage']['incomplete']['scored'])
        self.assertTrue(all(x['end']<='2024-09-30' for x in q['months']))
        p=q['summaries']['standard']['breadth']
        self.assertEqual(p['all']['months'],44)
        self.assertEqual(p['following']['months'],32)
        self.assertEqual(p['rolling_years'],33)
        self.assertEqual(p['all']['sales'],1)
        self.assertEqual(p['all']['purchases'],1)
        self.assertIsNotNone(q['summaries']['standard']['omit_best'])
    def test_signal_precedes_entry(self):
        i=DATES.index(date(2021,1,29))
        a=read(raw(v=lambda n,k:n+1 if n<i else 2))
        pairs,_,_=intervals(a)
        self.assertTrue(pairs[0]['breadth'])
        self.assertEqual(pairs[0]['open'],2)
        self.assertFalse(pairs[1]['breadth'])
    def test_flat_account(self):
        a=read(raw(v=lambda n,k:100))
        q=score(a)
        for k,(f,r) in COSTS.items():
            b=q['summaries'][k]
            self.assertEqual(b['breadth']['all']['ending_value'],fmt(START))
            self.assertEqual(b['breadth']['all']['fees'],fmt(D(0)))
            self.assertNotIn('omit_best',b)
            end=(START-f)*(1-r)/(1+r)-f
            self.assertEqual(b['passive']['all']['ending_value'],fmt(end))
            self.assertEqual(b['passive']['all']['fees'],fmt(START-end))
    def test_round_trips(self):
        pairs,_,_=intervals(read(raw()))
        for k in COSTS:
            mask=[(i%3>0) for i in range(len(pairs))]
            m=ledger(pairs,mask,'x',k)
            self.assertEqual(sum(x['sold'] for x in m),15)
            self.assertEqual(sum(x['bought'] for x in m),15)
            self.assertEqual(m[-1]['units'],0)
            self.assertTrue(all(not x['cash'] or not x['units'] for x in m))
            self.assertAlmostEqual(float(sum(x['net'] for x in m)),float(sum(x['realized'] for x in m)))
    def test_illogical(self):
        pairs,_,_=intervals(read(raw()))
        self.assertRaises(ValueError,ledger,pairs,[None]*len(pairs),'x','low')
        self.assertRaises(ValueError,ledger,pairs[::2],[False]*len(pairs[::2]),'x','low')
        crash=[dict(pairs[0],close=D('1e-12'))]
        self.assertRaises(ValueError,ledger,crash,[True],'x','low')
    def test_frozen_history(self):
        q=score(read(raw(DATES[:253]),DATES[252]))
        self.assertEqual(q['months'],[])
        self.assertEqual(q['assessment']['simulation_check'],'failed')
    def test_depleted_path_withheld(self):
        q=score(read(raw(v=lambda n,k:n%230+2)))
        self.assertTrue(q['coverage']['withheld_paths'])
        self.assertEqual(q['assessment']['simulation_check'],'failed')
        self.assertEqual(q['summaries']['standard']['cash']['all']['ending_value'],fmt(START))
        for record in q['coverage']['withheld_paths']:
            self.assertNotIn(record['strategy'],q['summaries'][record['cost']])
    def test_all_costs_identical_decisions(self):
        q=score(read(raw(v=lambda n,k:n%230+500)))
        for method in ('breadth','cash','trend','passive'):
            paths=[[m['active'] for m in q['months'] if m['strategy']==method and m['cost']==cost] for cost in COSTS]
            self.assertEqual(paths[0],paths[1])
            self.assertEqual(paths[0],paths[2])

if __name__=='__main__':
    unittest.main()
