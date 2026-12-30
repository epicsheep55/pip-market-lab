"""Reconcile committed public observations, price comparisons and raw field checks."""
from observe import history_before,D,SET,OUT,check,receipt,prior,old,safe,need,dig,value,time,sys,json
from arrays import book
import compare,validate,wire
from copy import deepcopy
STORE=D/'checked'
def normalize(pin,slot):
    slots,lock=check(pin)
    due=slots[slot]
    history_before(slots,lock,due+90,pin)
    q=lock['request']
    rec=OUT/(slot+'.json')
    sel,bank,cfg,_=prior.catalog()
    info=dict(slot=slot,bank=None,clock=None,reason='no observation',record=None,
               pools={k:dict(ok=False,why='no bank')for k in sorted(sel)},
               books={k:dict(label='unavailable',why='no bank')for k in sorted(sel)})
    if not rec.exists():
        need(time.time()>=due+90,'open period')
        return info
    meta=receipt(slot,due,pin,q)
    info.update(record=dig(rec))
    task=meta['task']
    if task is None:return info|dict(reason=meta['reason'])
    if task['status']!='ok':return info|dict(reason=task['status'])
    raw=safe(OUT/task['file'])
    num,current=old.decode(raw,q)
    at=old.clock(current,num)
    need((at,num)==(task['clock'],task['bank']),'clock')
    info.update(bank=num,clock=at,reason=None)
    for key,row in sorted(sel.items()):
        try:p=prior.bound_pool(key,row,bank,cfg[key],current,at)
        except (ValueError,KeyError,TypeError,ArithmeticError,AttributeError,IndexError)as e:
            whys={'unexpected config','inactive','unsupported fee mode','unrecognized extension',
                'fee identity','fee range','tick interval','fee config','spacing mismatch','decimals',
                'insufficient indicated inventory','start near boundary','tick mismatch',
                'tick boundary disagreement','number out of bounds'}
            why=str(e)if str(e)in whys else 'identity or state'
            info['pools'][key]=dict(ok=False,why=why)
            info['books'][key]=dict(label='unavailable',why=why)
            continue
        info['pools'][key]=p
        try:info['books'][key]=book(row['public_id'],p,lock['sources'][key]['slots'],current)
        except (ValueError,KeyError,TypeError,ArithmeticError,AttributeError,IndexError)as e:
            reasons={'extension required','starting array outside coverage','tick address','bitmap format',
                'expected tick data missing','tick identity','tick span or extensions','tick layout',
                'inconsistent liquidity','inactive location','tick index','count or bitmap disagreement',
                'tick request shape','tick neighborhood mismatch','bank mismatch','unqueried ticks'}
            info['books'][key]=dict(label='unavailable',why=str(e)if str(e)in reasons else 'identity or state')
    m=wire.body(wire.DIR/'public-identities.json',wire.MARKETS)
    original=wire.body(wire.DIR/'capture-lock.json',wire.CAPTURE)
    validate.verify_bank(m,original,lock,wire.decode(raw),info,task['end'])
    return info

def released(slot,pin):
    view=normalize(pin,slot)
    need(safe(STORE/(slot+'.json'))==value(view),'normalized state changed')
    return view

def release(pin,slot):
    result=normalize(pin,slot)
    name=STORE/(slot+'.json')
    prior.seal(name,result)
    print(slot,dig(name),result['clock'],result['bank'],result['reason'])
    for key,b in result['books'].items():
        print(key,len(b['levels']) if 'levels'in b else b['why'])

def score(pin,n):
    need(n in (1,2),'window count')
    data=[];source={}
    for j in range(1,n+1):
        names=(str(j)+'a',str(j)+'b')
        for name in names:source[name]=dig(STORE/(name+'.json'))
        data.append(compare.review(*(released(k,pin)for k in names)))
    totals=compare.aggregate([r for frame in data for r in frame['rows']])
    page=dict(version=1,query=pin,through=n,windows=data,counts=totals,sources=source)
    report=STORE/('Results-'+str(n)+'.json')
    prior.seal(report,page)
    print(report.name,dig(report),totals)
    for r in data[-1]['rows']:
        new=r['expanded']
        status=new['sell']if new['buy']['available']else new['buy']
        print(r['asset'],r['style'],r['category'],status.get('reason'),new['cost'])
    return page
if __name__=='__main__':
    op,pin,slot=sys.argv[1:]
    if op=='release':release(pin,slot)
    elif op=='score':score(pin,int(slot))
    else:raise SystemExit('expected release or score')
