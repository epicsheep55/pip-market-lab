"""Generated candle fragments only. No path for reading market data."""
import hashlib,io,runpy,sys
from pathlib import Path
from types import SimpleNamespace
b=SimpleNamespace(**runpy.run_path(str(Path(__file__).with_name('bars.py'))))
def exercise():
    head=b.COLUMNS+b'\n'
    row=b'JUPUSDT,100,0001,1.99999999,0.00000001,1.5\n'
    first=head+row
    sample=first+row.replace(b'100',b'400')+row.replace(b'JUPUSDT',b'RAYUSDT')
    def get(raw,pin=None):
        return b.ingest(io.BytesIO(raw),100,start=100,stop=700,pin=pin)
    digest=hashlib.sha256(sample).hexdigest()
    data,got=get(sample,pin=digest)
    assert got==digest
    assert list(data)==list(b.SYMBOLS)
    a,c,z=data.values()
    assert a.o[0]==10**8 and a.h[0]==199999999 and a.l[0]==1 and a.c[0]==150000000
    assert all(row[1]==row[2]==0 for row in (a.o,a.c,a.l,a.h))
    assert a.status()==dict(received=2,absent=4,missing_runs=2,max_missing_run=2)
    assert c.status()==dict(received=0,absent=6,missing_runs=1,max_missing_run=6)
    assert z.status()==dict(received=1,absent=5,missing_runs=1,max_missing_run=5)
    bad=[b'',row,head+b'\n',sample.replace(b'\n',b'\r\n'),sample.rstrip(),
         first+row,sample+row.replace(b'100',b'200'),
         head+row.replace(b'100',b'400')+row,head+row.replace(b'JUPUSDT',b'OTHER'),
         head+row.rstrip()+b',7\n']
    bad+=[head+row.replace(b'100',x)for x in [b'0',b'101',b'700',b'-1',b'200.0']]
    bad+=[head+row.replace(b'1.5',x)for x in [b'0',b'3',b'1e0',b'NaN',b'-1',b'',b'1.000000001',b' 1']]
    bad+=[head+row.replace(b'0001,',b'2,'),head+row.replace(b'1.99999999',b'0.9')]
    for raw in bad:
        try:get(raw)
        except ValueError:continue
        raise AssertionError('invalid fragment accepted')
    try:get(sample,pin='0'*64)
    except ValueError:pass
    else:raise AssertionError('wrong digest accepted')
    assert b.STOP-b.START==1005*86400
    return dict(parser_invalid=len(bad)+1,empty_instrument_retained=True,
                gap_slots_kept=True,price_precision_verified=True,calendar_days=1005)
if __name__=='__main__':
    if not __debug__:raise RuntimeError('assertions disabled')
    print(exercise())
