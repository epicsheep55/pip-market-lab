"""Fix the secondary cost diagnostic before collecting any of the planned prices."""
from verify import HERE,sha,dump,read,DIRS,ok
import time,sys
ORDER=('Charges.md','fee_limits.py','prices.py','test_fee.py','test_price_limits.py')
def declare():
    start=1798398000
    h=HERE.parent/'small_quotes'
    q=h/'Freeze.json'
    ok(sha(read(q))==DIRS['Quotes'][2] and not any((h/'observations').iterdir())and time.time()<start)
    lock=HERE/'Charge-protocol.json'
    ok(lock.resolve()==lock and not lock.exists()and not lock.is_symlink())
    f=dump(dict(at=time.time(),base=sha(read(q)),files={fn:sha(read(HERE/fn)) for fn in ORDER}))
    with lock.open('xb')as p:p.write(f)
    ok(f==read(lock))
    print(sha(f))
if __name__=='__main__':declare()
