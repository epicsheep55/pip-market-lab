"""Retrospective reference check. Financials and rule were pinned separately."""
from pathlib import Path
import csv,datetime,sys,io
from fractions import Fraction as Q
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import check as c
import reconcile as r
def reference():
    financials=r.readpin()
    original=c.inputrows()
    raw=(here/'Secondary.csv').read_bytes()
    used={}
    checks=[]
    for row in csv.DictReader(io.StringIO(raw.decode('ascii'))):
        symbol=row['symbol']
        day=datetime.date.fromisoformat(row['close'])
        assert day.month==12 and day.day==31 and day.year in (2024,2025)
        assert (symbol,day) not in used
        # The filing date is checked on the financials. The later supplements report the price only retrospectively.
        applicable=max((k for k in original if k[0]==symbol and original[k]['filed']<day.isoformat()),key=lambda k: original[k]['filed'])
        x=original[applicable]
        age=(day-datetime.date.fromisoformat(x['filed'])).days
        assert 0<age<=395
        assert financials[applicable]['financials_pass']
        assert row['Citi_cents']==row['other_cents']
        assert row['Citi_reference']!=row['corroboration']
        closes=used[symbol,day]=int(row['Citi_cents'])
        y=Q(c.cash(x)*100,closes*c.shares(x))
        high=financials[applicable]['illustrative_normalized_price']['max_cents']
        assert (y>=Q(3,100))==(closes<=high)
        checks.append(dict(ticker=symbol,date=day.isoformat(),cents=closes,fiscal_year=applicable[1],
            annual_filed=x['filed'],age_days=age,closing_yield_pct=c.display(100*y,10),
            max_cents=high,valuation_pass=closes<=high,raw_gap_cents=closes-high))
    assert len(used)==4
    changes={}
    for sym in ('NVDA','GOOGL'):
        old,new=(used[sym,datetime.date(year,12,31)] for year in (2024,2025))
        changes[sym]=c.display(Q(100*(new-old),old),10)
    return dict(script=c.sha(Path(__file__).read_bytes()),inputs=c.sha(raw),original_seal=r.seal,
        note="Later reference prices only. No dividends, transaction expenses, taxation, trades or verified availability.",
        raw_change_percent=changes,events=checks,total_matches=len(used))
if __name__=='__main__':r.save('Secondary.json',reference())
