"""Synthetic timing and source failures before the held-out data release."""
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import csv,datetime as dt,io
from collections import Counter
from decimal import Decimal, InvalidOperation
import source as s

def tab(*r):
    out=io.StringIO()
    csv.writer(out,lineterminator='\n').writerows(r)
    return out.getvalue().encode('ascii')

class Calendar(unittest.TestCase):
    def test_days(self):
        by_year=Counter(d.year for d in s.us_days())
        self.assertEqual({yr:by_year[yr] for yr in range(2015,2026)},
            {2015:252,2016:252,2017:251,2018:251,2019:252,2020:253,2021:252,2022:251,2023:250,2024:252,2025:250})
        self.assertFalse(set(map(dt.date.fromisoformat,('2018-12-05','2025-01-09','2022-06-20')))&set(s.us_days()))
        self.assertIn(dt.date(2021,12,31),s.us_days())
    def test_crypto(self):
        days = list(s.days(*s.CRYPTO_DAYS))
        self.assertEqual(len(days),2587)
        self.assertIn(dt.date(2020,2,29),days)
        self.assertIn(dt.date(2024,2,29),days)
    def test_fx(self):
        d=[dt.date(2021,5,27),dt.date(2021,5,28)]
        cols=['Date']+s.COLUMNS
        row=[str(d[0])]+list(range(1,len(s.COLUMNS)+1))
        row2=[str(d[1])]+[1]*len(s.COLUMNS)
        self.assertEqual(s.parse_fund(tab(cols,row,row2),d)[d[0]],Decimal(13))
        for case in [[row],[row,row],[row2,row],[row[1:],row2],[row,row2,row],[[],row],[row+['x'],row2]]:
            with self.assertRaises(ValueError):s.parse_fund(tab(cols,*case),d)
        for x in ('-1','0','NaN','Infinity','','--'):
            with self.assertRaises((ValueError, InvalidOperation)):s.parse_fund(tab(cols,row,row2[:-1]+[x]),d)
        with self.assertRaises(ValueError):s.parse_fund(tab(cols[::-1],row,row2),d)
    def test_coin(self):
        coin=['date','open','high','low','close']
        vol=['open_ms','volume','close_ms','trades']
        d=dt.date(2024,5,28)
        ms=(d-s.EPOCH).days*86400000
        x=[str(d),3,10,2,9]
        y=[ms,98,ms+86399999,11]
        self.assertEqual(s.parse_coin(tab(coin,x),tab(vol,y),[d])[d],(3,10,2,9,98))
        for k,v in enumerate([str(d+s.DAY),1,8,4,'1.123456789']):
            with self.assertRaises(ValueError):s.parse_coin(tab(coin,x[:k]+[v]+x[k+1:]),tab(vol,y),[d])
        for k,v in enumerate([ms+1,0,ms+86400000,0]):
            with self.assertRaises(ValueError):s.parse_coin(tab(coin,x),tab(vol,y[:k]+[v]+y[k+1:]),[d])
        with self.assertRaises(ValueError):s.parse_coin(tab(coin,x,x),tab(vol,y),[d])
        with self.assertRaises(ValueError):s.parse_coin(tab(coin,x),tab(vol,y,y),[d])
if __name__=='__main__':unittest.main()
