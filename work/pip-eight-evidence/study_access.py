"""Log a missed market observation without recording a wallet ID, balance or key."""
import sys,time
import native as n
from native import ok,ROOT,read
CLOCK={key:n.stamp('2026-12-26T'+t)for key,t in zip(
 ('sol1','sol2','sol3','slip1','slip2','slip3','pair1','pair2','pair3','pool1','pool2'),
 ('00:05','06:05','12:05','00:25','06:25','12:45','00:37','06:37','11:32','01:05','12:05'))}
def verify(key,x):
    ok(key in CLOCK and x['key']==key and x['at']>=CLOCK[key]and (key.startswith('pool') or x['at']<CLOCK[key]+(1200 if key.startswith('pair')else 600)),'wrong observation time')
    ok(x['reason']in ('live session','manual stop','no idle window'),'unrecognized status')
def state():
    folder=ROOT.parents[1]/'outputs/crypto_consensus/runtime/mainnet'
    if (folder/'STOP').exists():return 'manual stop'
    s=read(folder/'status.json')
    port=s['portfolio']
    if (port.get('authorized')is True or port.get('armed')is True or port.get('connected')is True):return 'live session'
    if (not (folder/'DISARM').exists() or port.get('positions')!=[]or port.get('pending')is not False
        or s.get('mode')!='live' or port.get('connected')is not False or port.get('authorized')is not False or port.get('armed')is not False):return 'no idle window'
    ok(time.time()-s['at']<155,'scanner not recent')
    return 'available'
def record(key):
    reason=state()
    if reason=='available':print(reason);return
    item=dict(key=key,reason=reason,at=time.time())
    verify(key,item)
    print(n.write('access-'+key+'.json',item),reason)
def readings():
    result=[]
    for k,t in sorted(CLOCK.items(),key=lambda y:y[1]):
        f=ROOT/('access-'+k+'.json')
        if not f.exists():continue
        x=read(f);verify(k,x)
        label='Six-hour price'if k.startswith('sol')else 'Slippage'if k.startswith('slip')else 'Screening size'if k.startswith('pair')else 'Pool archive'
        result.append(dict(test=label,when=n.iso(t),reason=x['reason'],key=k))
    return result
if __name__=='__main__':
    k=sys.argv[1]
    if k=='status':print(state())
    else:record(k)

