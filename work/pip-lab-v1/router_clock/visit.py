"""Read a single bounded public visit when explicitly invoked, then exit."""
from contract import *
import http.client, urllib.parse

HOST='transaction-v1.raydium.io'

def target(name,reverse,qty):
    check(name in names and type(reverse)==bool and p.positive(qty),'arguments')
    check(reverse or qty==INPUT,'amount')
    m=p.identity()[0]
    buy,sell=(name,'USDC') if reverse else ('USDC',name)
    return '/compute/swap-base-in?'+urllib.parse.urlencode(dict(
        inputMint=m[buy],outputMint=m[sell],amount=qty,slippageBps=BPS,txVersion='V0'))

def request(name,rev,qty,sent):
    con=http.client.HTTPSConnection(HOST,timeout=4)
    try:
        con.request('GET',target(name,rev,qty),headers={'Accept':'application/json','Cache-Control':'no-cache'})
        r=con.getresponse()
        if (300<=r.status<400 or r.status in (401,402,403,407,418,429,451)
            or r.getheader('Retry-After') is not None or r.getheader('WWW-Authenticate') is not None):
            raise Invalid('denied')
        body=r.read(MAXLEN+1)
        got=now()
        if r.status!=200:
            if halted(body[:4096].decode('utf8','ignore')): raise Invalid('denied')
            raise Invalid('http')
        check(r.headers.get_content_type()=='application/json','denied')
        check(r.getheader('Content-Encoding')in(None,'identity'),'shape')
        values=parse(body,name,rev,qty)
        date=p.date_ms(r.headers.get_all('Date',[]),r.headers.get_all('Age',[]),sent,got)
        return dict(status='ok',got=got,server=date,**values)
    finally:
        con.close()

def slotpath(i):
    tick(i)
    return HERE/f'Visit-{i:02d}.json'

def started(i):
    tick(i)
    return HERE/f'Start-{i:02d}.json'

def parentseal(pin):
    f=HERE/'Seal.json'
    check(digest(read(f))==pin and re.fullmatch('[a-f0-9]{64}',pin),'seal')
    s=take_json(f)
    check(s['inputs']==inputs() and s['time']<FIRST,'frozen inputs')
    return s

def prior_list(i,hashes,pin):
    check(len(hashes)==i,'hash count')
    prior=[]
    for k,h in enumerate(hashes):
        if h=='missing':
            check(not slotpath(k).exists() and not started(k).exists(),'unresolved observation')
            prior.append(None)
            continue
        check(h==digest(read(slotpath(k))),'prior receipt')
        entry=take_json(slotpath(k))
        marker=take_json(started(k))
        check(marker['prior']==hashes[:k] and marker['pin']==pin and marker['index']==k,'earlier inputs')
        check(entry['marker']==digest(read(started(k))),'start marker')
        validate(entry,prior,k)
        check(not entry['halted'],'service denied')
        prior.append(entry)
    return prior

ISSUES={'shape','units','asset','terms','quantity','minimum','impact','other_path','fee',
        'bad_pool','denied','clock','no_offer','transport','http','timeout'}
SKIP={'absent_lot','denied_stop','visit_end','bad_lag'}

def visit(i, prior, marker, reader=request, epoch=now, pause=time.sleep):
    start=epoch()
    check(tick(i)<=start<tick(i)+WIDTH,'outside window')
    obj={'index':i,'start':start,'marker':marker,'quotes':{},'halted':False}
    out=obj['quotes']
    last=None
    deadline=tick(i)+WIDTH
    late=False
    for name,delay,orig,lot in labels(i):
        k=getkey(name,delay,lot)
        qty,src=qty_for(prior,obj,name,delay,orig,lot)
        if qty is None:
            out[k]={'status':'absent_lot'}
            continue
        if obj['halted']:
            out[k]={'status':'denied_stop'}
            continue
        if last is not None:
            wait=(last+1500-epoch())/1000
            if wait>0:pause(wait)
        sent=epoch()
        if last is not None:check(sent>=last+1250,'spacing')
        if late or sent>deadline-9000:
            late=True
            out[k]={'status':'visit_end'}
            continue
        if src is not None and not intime(delay,sent,src):
            out[k]={'status':'bad_lag','attempted':sent}
            continue
        check(p.positive(qty),'amount')
        last=sent
        try:
            ans=reader(name,lot!='buy',qty,sent)
        except Invalid as exc:
            ans={'status':str(exc) if str(exc) in ISSUES else 'shape','got':epoch()}
        except (OSError,http.client.HTTPException):
            ans={'status':'transport','got':epoch()}
        if ans['status']=='denied':
            obj['halted']=True
        elif ans['got']>=deadline:
            late=True
            ans={'status':'timeout','got':ans['got']}
        out[k]=dict(sent=sent,qty=qty,**ans)
    obj.update(end=epoch(),selection=rank(obj))
    validate(obj,prior,i)
    return obj

def validate(obj,prior,i):
    check(len(prior)==i and obj['index']==i and type(obj['index'])==int,'wrong snapshot')
    check(set(obj)=={'index','start','end','marker','quotes','halted','selection'},'unexpected fields')
    check(re.fullmatch('[0-9a-f]{64}',obj['marker']),'marker')
    check(all(type(obj[x])==int for x in ('start','end')) and tick(i)<=obj['start']<tick(i)+WIDTH and obj['end']>=obj['start'],'visit time')
    check(type(obj['halted'])==bool and type(obj['quotes'])==dict,'snapshot')
    check(set(obj['quotes'])=={getkey(name,delay,lot) for name,delay,orig,lot in labels(i)},'observation count')
    start=previous=None
    denied=False
    latest=tick(i)+WIDTH
    for name,delay,orig,lot in labels(i):
        r=obj['quotes'][getkey(name,delay,lot)]
        st=r['status']
        qty,src=qty_for(prior,obj,name,delay,orig,lot)
        if st in SKIP:
            check(set(r)==({'status','attempted'} if st=='bad_lag' else {'status'}),'extra')
            if qty is None:check(st=='absent_lot','no lot')
            elif denied:check(st=='denied_stop','halt')
            elif st=='visit_end':check(obj['end']>latest-9000,'premature end')
            else:
                attempt=r['attempted']
                check(st=='bad_lag' and src is not None and type(attempt)==int
                      and (previous or obj['start'])<=attempt<=min(latest-9000,obj['end'])
                      and not intime(delay,attempt,src),'false omission')
                previous=attempt
            continue
        check(not denied and qty is not None and p.positive(r['qty']) and r['qty']==qty,'lot')
        sent,got=r['sent'],r['got']
        check(type(sent)==type(got)==int and obj['start']<=sent<=latest-9000 and sent<=got<=obj['end'],'time')
        check(start is None or sent>=start+1250 and sent>=previous,'order')
        check(src is None or intime(delay,sent,src),'quote lag')
        start,previous=sent,got
        common={'sent','got','status','qty'}
        if st=='ok':
            check(set(r)==common|{'expected','minimum','server','path'},'fields')
            check(got<latest and got-sent<=5500,'late')
            check(type(r['server'])==int and r['server']%1000==0 and sent-5000<=r['server']<=got+1000
                  and got-r['server']<=8000,'server time')
            check(p.positive(r['expected']) and p.positive(r['minimum']) and
                  r['minimum']==r['expected']*(10000-BPS)//10000,'minimum')
            path=r['path']
            check(type(path)==list and 1<=len(path)<=2 and len(set(path))==len(path)
                  and all(re.fullmatch(r'[0-9a-f]{64}',x) for x in path)
                  and (name!='WSOL' or len(path)==1),'route')
        else:
            check(st in ISSUES and set(r)==common,'status')
            if st=='timeout':check(got>=latest,'deadline')
            if st=='denied': denied=True
    check(obj['halted']==denied and obj['selection']==rank(obj),'rank or stop')

def collect(i,pin,hashes):
    parentseal(pin)
    check(tick(i)<=now()<tick(i)+WIDTH-9000,'late or early')
    check(not any(slotpath(j).exists() or started(j).exists()for j in range(i,N)),'already attempted')
    prior=prior_list(i,hashes,pin)
    marker=save(started(i),{'index':i,'at':now(),'pin':pin,'prior':hashes})
    obj=visit(i,prior,marker)
    parentseal(pin)
    print('visit',i,save(slotpath(i),obj),'denied',obj['halted'])
    from collections import Counter
    print('observations',dict(Counter(v['status']for v in obj['quotes'].values())),'choice',obj['selection'])

if __name__=='__main__':
    check(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
          __debug__ and sys.version_info[:2]==(3,12),'isolated Python 3.12')
    args=sys.argv[1:]
    if args==['seal']:
        check(now()<FIRST and not list(HERE.glob('Start-*.json')),'study started')
        print('seal',save(HERE/'Seal.json',{'inputs':inputs(),'time':now()}))
    elif len(args)>=3 and args[0]=='collect':
        collect(int(args[1]),args[2],args[3:])
    else:raise SystemExit('Requires one explicit visit index and its prior receipts')
