"""One manual snapshot per permitted window. Only preselected public market accounts."""
import json,hashlib,httpx,time,sys
from arrays import D,prior,old,coordinates,signed,PROGRAM
from extract import safe,need,dig,value,once
PIN='c310d84c3ff889a66d3a32f06458bcf8cbc1bd705d5f61666035e887f42a0d8b'
PROTO=D/'Protocol.json'
SET=D/'Query.json'
OUT=D/'records'
def verified():
    need(dig(PROTO)==PIN,'protocol changed')
    m=old.strict(safe(PROTO))
    need(m['original']==prior.PIN and m['plan']==dig(D/'Plan.md'))
    prior.confirm(m['pricing'])
    for name,h in m['sources'].items():need(dig(D.parent/name)==h,'source changed')
    need(m['targets']=={'1a':1798391280,'1b':1798392300,'2a':1798392960,'2b':1798393980})
    return m['targets']
def in_time(t,due):
    return due<=t<due+90

def select(sel,archive,q,snaps):
    """Use archived states only to choose the address of each center."""
    ids=list(q['params'][0])
    need(len(ids)==30 and q==old.query(ids,q['params'][1]['minContextSlot']))
    sources={}
    for key,row in sorted(sel.items()):
        addr=row['public_id']
        raw=old.account(archive[addr],PROGRAM,1544)
        spacing=old.number(raw,235,2)
        tick=signed(raw,269,4)
        ref='access'
        for slot,state in reversed(snaps):
            p=state['pools'][key]
            if p.get('ok')is True:
                need(p['spacing']==spacing)
                tick=p['tick'];ref=slot
                break
        regs=coordinates(addr,tick,spacing)
        sources[key]=dict(origin=ref,slots=regs,pool=addr,spacing=spacing,tick=tick)
        ids.extend(r['address']for r in regs)
    need(len(ids)==51 and len(set(ids))==51)
    return sources,old.query(ids,q['params'][1]['minContextSlot'])

def history():
    prior_stopped=False
    snapshots=[];hashes={}
    for s in sorted(prior.DUE,key=prior.DUE.get):
        doc=prior.normalized(s)
        snapshots.append((s,doc))
        hashes[s]=dig(prior.KIND/(s+'.json'))
        if prior.ticket(s).exists():
            meta=prior.read(s,prior.PIN)
            prior_stopped|=any(task['stop']for task in meta['jobs'].values())
        else:prior_stopped|=(prior.RANGE/(s+'.start')).exists()
    sel,bank,_,q=prior.catalog()
    info,request=select(sel,bank,q,snapshots)
    return dict(sources=info,history=hashes,blocked=prior_stopped,request=request)

def governing():
    return {k:dig(D/k) for k in ('observe.py','arrays.py','multi.py','reprice.py',
        'test_arrays.py','test_multi.py','test_reprice.py','compare.py','verify.py','validate.py','test_observe.py','test_compare.py','test_validate.py')}

def freeze():
    slots=verified()
    need(prior.DUE['9b']<=time.time()<min(slots.values()),'design window closed')
    need(OUT.is_dir()and OUT.resolve()==OUT and not any(OUT.iterdir()),'existing observations')
    h=history()
    at=time.time()
    need(at<min(slots.values()),'too late')
    once(SET,value(dict(protocol=PIN,locked=at,files=governing(),**h)))
    print('fixed',dig(SET),'stop',h['blocked'],'origins',[(k,r['origin']) for k,r in h['sources'].items()])

def check(pin):
    slots=verified()
    need(dig(SET)==pin,'query changed')
    fixed=old.strict(safe(SET))
    need(prior.DUE['9b']<=fixed['locked']<min(slots.values()))
    need(safe(SET)==value(dict(protocol=PIN,locked=fixed['locked'],files=governing(),**history())))
    need(prior.URL==old.RPC=='https://api.mainnet-beta.solana.com')
    return slots,fixed

def decode(raw,request):
    result=old.strict(raw)
    need(result.get('jsonrpc')=='2.0'and type(result['id'])is int and result['id']==7,
         'RPC identity')
    if 'error'in result:
        # Never make additional observations after an RPC refusal, including unknown refusals.
        return ('rpc refusal',True,None,None)
    num,bank=old.decode(raw,request)
    t=old.clock(bank,num)
    need(type(t)is int,'clock')
    return ('ok',False,t,num)

def pull(client,key,due,req):
    begin=time.time()
    need(in_time(begin,due),'outside window')
    raw=b''
    fail=True;status='request incomplete'
    chain=slot=None
    try:
        with client.stream('POST',prior.URL,json=req)as response:
            code=response.status_code
            if code!=200:
                status='http '+str(code)
                fail=True
            else:
                buf=bytearray()
                for part in response.iter_bytes(16384):
                    need(len(buf)+len(part)<=1350000 and time.time()-begin<=13,'over budget')
                    buf.extend(part)
                raw=bytes(buf)
                status,fail,chain,slot=decode(raw,req)
    except (httpx.HTTPError,ValueError,TypeError,KeyError,OverflowError,ArithmeticError,AttributeError,IndexError)as exc:
        status='invalid '+type(exc).__name__
    end=time.time()
    if status=='ok':
        if not in_time(end,due):status='late'
        elif not -2<=end-chain<=60:status='clock lag'
    if status!='ok':raw=b'';chain=slot=None
    f=OUT/(key+'.raw')
    once(f,raw)
    return dict(start=begin,end=end,stop=fail,status=status,file=f.name,hash=dig(f),
        clock=chain,bank=slot)

def receipt(key,when,pin,request):
    meta=OUT/(key+'.json')
    rec=old.strict(safe(meta))
    need(rec['key']==key and rec['lock']==pin and in_time(rec['at'],when),'reading')
    need(old.strict(safe(OUT/(key+'.start')))==dict(key=key,at=rec['at'],lock=pin))
    task=rec['task']
    if task is None:
        need(not (OUT/(key+'.raw')).exists() and rec['reason']in ('earlier refusal','scanner unavailable'))
    else:
        p=OUT/(key+'.raw')
        need(task['hash']==dig(p) and task['file']==p.name and rec['reason']is None)
        need(type(task['stop'])is bool and rec['at']<=task['start']<=task['end']and in_time(task['start'],when))
        if task['status']=='ok':
            need(in_time(task['end'],when)and -2<=task['end']-task['clock']<=60)
            need(decode(safe(p),request)==('ok',task['stop'],task['clock'],task['bank']))
        else:
            need(safe(p)==b''and task['clock']is None and task['bank']is None)
            status=task['status']
            need(isinstance(status,str) and status,'missing result')
            need(task['stop']==(status not in ('late','clock lag')),'inconsistent stop')
            if status=='late':need(task['end']>=when+90,'early late status')
            if status=='clock lag':need(in_time(task['end'],when),'out of window')
    return rec

def history_before(slots,query,due,pin):
    stop=query['blocked']
    need(type(stop)is bool,'invalid inherited status')
    for k,t in sorted(slots.items(),key=lambda x:x[1]):
        if t>=due:break
        if not (OUT/(k+'.json')).exists():
            if (OUT/(k+'.start')).exists()or (OUT/(k+'.raw')).exists():stop=True
            continue
        r=receipt(k,t,pin,query['request'])
        if stop:need(r['task']is None and r['reason']=='earlier refusal','read after stop')
        else:
            need(r['reason']!='earlier refusal','unexplained stop')
            if r['task']is not None:stop=r['task']['stop']
    return stop

def collect(pin,key,mode):
    slots,f=check(pin)
    due=slots[key];q=f['request']
    stop=history_before(slots,f,due,pin)
    meta=OUT/(key+'.json')
    need(not meta.exists()and not (OUT/(key+'.raw')).exists())
    at=time.time()
    need(in_time(at,due),'outside window')
    lead=dict(key=key,at=at,lock=pin)
    once(OUT/(key+'.start'),value(lead))
    task=reason=None
    if stop:reason='earlier refusal'
    elif mode!='watch':reason='scanner unavailable'
    else:
        with httpx.Client(follow_redirects=False,timeout=7,trust_env=False)as c:
            task=pull(c,key,due,q)
    once(meta,value(dict(**lead,task=task,reason=reason)))
    print(dig(meta),receipt(key,due,pin,q))

if __name__=='__main__':
    args=sys.argv[1:]
    if args==['freeze']:freeze()
    elif len(args)==4 and args[0]=='take' and args[3]in ('watch','skip'):collect(*args[1:])
    else:raise SystemExit('Specify freeze or take LOCK SLOT MODE')
