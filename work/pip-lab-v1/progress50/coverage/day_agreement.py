"""Check day identities directly without requesting prices or writing a data retrieval list."""
from pathlib import Path
from contextlib import redirect_stdout
import sys,io,runpy,csv,json,hashlib
sys.path.insert(0,str(Path(__file__).resolve().parent))
from calendar_check import *
def verify():
    assert hashed(HERE/'SharedDays.json')=='2ed7907f6a1419efdf81a6e64560557190a4bb3ffcaa1874ab313db7d1f23a61'
    assert hashed(DIR/'Sales.csv')==json.loads((HERE/'Calendar.json').read_bytes())['files']['Sales.csv']
    peer=HERE.parent/'execution/round13/days.py'
    saved=sys.argv
    dst=io.StringIO()
    try:
        sys.argv=[str(peer),'--days']
        with redirect_stdout(dst):runpy.run_path(str(peer),run_name='__main__')
    finally:sys.argv=saved
    head,*matched=list(csv.reader(io.StringIO(dst.getvalue()),strict=True))
    assert head==['venue','base','day_utc']
    required=set()
    for r in rows(DIR/'Sales.csv'):
        if r['micro']not in ('0','200'): continue
        venue='Binance' if r['period']=='early' else 'KuCoin'
        for field in ('entry','exit'):
            required.add((venue,r['symbol'],r[field][:10]))
    assert sorted(required)==[tuple(row)for row in matched]
    assert len(required)==1012
    h=hashlib.sha256(dst.getvalue().encode('ascii')).hexdigest()
    assert h=='2b4655885c6053439b49df8adb2759cbe1030395458c924f16b7e7989baf10a9'
    print(len(required),'dates reconciled',h)
if __name__=='__main__':verify()
