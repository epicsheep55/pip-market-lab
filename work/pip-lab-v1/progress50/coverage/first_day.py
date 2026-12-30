"""Refuse a candidate source calendar without opening any market data or changing the exit."""
import csv,io,json,hashlib,sys
from datetime import datetime, timedelta
from pathlib import Path
if not(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12)and __debug__):
    raise RuntimeError('Run with Python 3.12 -B -I -S')
HERE=Path(__file__).resolve().parent
P=HERE.parent
def check(ledger,pin,slot):
    assert ledger.is_file() and ledger==ledger.resolve() and ledger.parent in (P,P/'transfer')
    b=ledger.read_bytes()
    assert hashlib.sha256(b).hexdigest()==pin
    times=[]
    for r in csv.DictReader(io.StringIO(b.decode('ascii')),strict=True):
        if r['rule']=='robustness/omit_jump' and r['micro']=='0' and r.get('span',r.get('period'))==slot:
            d,e,j=(datetime.fromisoformat(r[k])for k in ('decision','entry','exit'))
            assert d+timedelta(hours=1)==e<=j<=e+timedelta(hours=24)
            times.append((e,j))
    same=sum(e.day==j.day==1 for e,j in times)
    print(slot,len(times),'first-day entries',sum(e.day==1 for e,j in times),'exits',sum(j.day==1 for e,j in times),'both',same)
    return len(times),same
if __name__=='__main__':
    assert check(P/'Sales.csv','bda06cb56280fd46806e7b739d1c1b045bacd7dd592e0bc4a2ec140e929a6925','all')==(133,0)
    other=json.loads((P/'transfer/Receipt.json').read_bytes())
    assert check(P/'transfer/Sales.csv',other['files']['Sales.csv'],'early')==(123,0)
