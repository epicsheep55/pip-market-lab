"""Read a flat offline study folder using the Python standard library only."""
import json,sys,unittest,math
from hashlib import sha256
from pathlib import Path
D=Path(__file__).resolve().parent
if not(D/'interior.py').is_file():sys.path.insert(0,str(D.parent/'depth'))
import wire,compare,validate
from wire import need
PIN='c310d84c3ff889a66d3a32f06458bcf8cbc1bd705d5f61666035e887f42a0d8b'
PUBLIC=('wire.py','interior.py','Depth.md','public-identities.json','capture-lock.json','formula-lock.json')
PRICE=('compare.py','reprice.py','multi.py','validate.py','test_reprice.py','test_compare.py','test_multi.py')
REPORT=('Flat.md','verify_ranges.py','Ranges.json','Protocol.json','Plan.md','Query.json')
SLOTS=('1a','1b','2a','2b')
HISTORY=[str(n)+c for n in range(1,10)for c in ('a','b')]

def read(p):
    need(p.resolve()==p and p.is_file() and p.stat().st_size<=3000000,'unreadable input')
    return p.read_bytes()
def digest(p):
    return sha256(read(p)).hexdigest()
def make(data):
    return (json.dumps(data,allow_nan=False,sort_keys=True,separators=(',',':'))+'\n').encode()
def plain(p):
    raw=read(p);r=wire.decode(raw)
    need(raw==make(r),'unexpected encoding')
    return r
def inventory():
    expected=set()
    for line in read(D/'SHA256SUMS.txt').decode('ascii').splitlines():
        h,f=line.split('  ',1)
        need(Path(f).name==f and not f.startswith('.') and f not in expected,'names')
        need(digest(D/f)==h,'file mismatch '+f)
        expected.add(f)
    return expected
def relative(slot,ext):
    return D/('record-'+slot+ext)
def listing(n):
    files=set(PUBLIC+PRICE+REPORT)
    files.update('previous-'+k+'.json'for k in HISTORY)
    for k in SLOTS[:2*n]:
        files.add('view-'+k+'.json')
        for ext in ('.json','.raw','.start'):
            p=relative(k,ext)
            if p.exists():files.add(p.name)
    return files
def query():
    plan=wire.body(D/'Protocol.json',PIN)
    need(plan['targets']==dict(zip(SLOTS,(1798391280,1798392300,1798392960,1798393980))))
    need(plan['plan']==digest(D/'Plan.md')and plan['pricing']==digest(D/'formula-lock.json'))
    for f in PUBLIC[:3]:need(digest(D/f)==plan['sources']['depth/'+f],'protocol dependencies')
    meta=wire.body(D/'public-identities.json',wire.MARKETS)
    base=wire.body(D/'capture-lock.json',wire.CAPTURE)
    need(plan['original']==wire.CAPTURE)
    req=plain(D/'Query.json')
    pin=digest(D/'Query.json')
    need(req['protocol']==PIN and type(req['blocked'])is bool)
    need(base['due']['9b']<=req['locked']<plan['targets']['1a'],'query time')
    for f in PRICE:need(req['files'][f]==digest(D/f),'reading code '+f)
    need(set(req['history'])==set(HISTORY))
    seen={}
    for label in HISTORY:
        f=D/('previous-'+label+'.json')
        need(digest(f)==req['history'][label],'reference hash')
        sample=plain(f);need(sample['slot']==label,'earlier slot')
        for asset,row in sample['pools'].items():
            if row['ok']:seen[asset]=(row,label)
    origin,opts=base['request']['params']
    seq,setting=req['request']['params']
    need(opts==setting and len(set(seq))==len(seq)==51 and origin==seq[:30],'roster')
    need(req['request']|dict(params=base['request']['params'])==base['request'],'method')
    need(set(req['sources'])==set(meta['groups']))
    next_pos=30
    for group,ref in sorted(req['sources'].items()):
        if group in seen:
            row,label=seen[group]
            need(ref['origin']==label and row['tick']==ref['tick']and row['spacing']==ref['spacing'],'origin')
        else:need(ref['origin']=='access','earlier reference')
        need(ref['pool']==meta['groups'][group]['pool']and len(ref['slots'])==3)
        span=wire.number(ref['spacing'])*60;tick=wire.number(ref['tick'])
        need(60<=span<=60000)
        for i,part in enumerate(ref['slots']):
            need(part['start']==span*(tick//span+i-1)and part['address']==seq[next_pos],'interval')
            next_pos+=1
    return pin,plan['targets'],meta,base,req
def period(t,due):
    return type(t)in(float,int)and due<=t<due+90
def empty(state,why,names,key,record):
    ref=dict(slot=key,bank=None,clock=None,record=record,reason=why,
          pools={k:dict(ok=False,why='no bank')for k in names},
          books={k:dict(label='unavailable',why='no bank')for k in names})
    need(state==ref,'missing bank must leave all paths unavailable')
def inspect(slot,due,pin,stopped,req,base,meta):
    name=D/('view-'+slot+'.json')
    state=plain(name);need(state['slot']==slot,'observation')
    start,record,raw=(relative(slot,e)for e in ('.start','.json','.raw'))
    tags=meta['groups']
    if not record.exists():
        empty(state,'no observation',tags,slot,None)
        return state,stopped or start.exists()or raw.exists(),None
    r=plain(record)
    need(r['key']==slot and r['lock']==pin and period(r['at'],due),'receipt')
    need(plain(start)==dict(key=slot,at=r['at'],lock=pin),'time metadata')
    h=digest(record)
    need(state['record']==h,'metadata digest')
    t=r['task']
    if stopped:need(t is None and r['reason']=='earlier refusal','provider stop')
    else:need(r['reason']!='earlier refusal','unexplained refusal')
    if t is None:
        need(not raw.exists()and r['reason']in ('earlier refusal','scanner unavailable'))
        empty(state,r['reason'],tags,slot,h)
        return state,stopped,None
    need(t['file']==slot+'.raw'and digest(raw)==t['hash']and r['reason']is None,'payload')
    need(type(t['stop'])is bool and r['at']<=t['start']<=t['end']and period(t['start'],due))
    if t['status']!='ok':
        failed=t['status']
        need(isinstance(failed,str)and failed and t['stop']==(failed not in ('late','clock lag')))
        need(read(raw)==b''and t['clock']is None and t['bank']is None,'unused packet')
        if failed=='late':need(t['end']>=due+90)
        if failed=='clock lag':need(period(t['end'],due))
        empty(state,failed,tags,slot,h)
        return state,t['stop'],None
    need(state['reason']is None and not t['stop']and period(t['end'],due),'successful read')
    need(t['clock']==state['clock'] and t['bank']==state['bank']and -2<=t['end']-t['clock']<=60,'slot')
    packet=wire.decode(read(raw))
    verified=validate.verify_bank(meta,base,req,packet,state,t['end'])
    return state,False,verified
def trace(report):
    """Check chaining and identify reused opening or sale calculations in added paths."""
    extra={};touches=0;covered=set();overlap=0
    results=[];seen=set()
    for phase in report['windows']:
        need(len(phase['rows'])==6)
        for pair in phase['rows']:
            coin=pair['asset']
            key=(phase['open'],coin,pair['style'])
            need(key not in seen and coin in ('RAY','PYTH','JUP')and pair['style']in ('direct','bridge'))
            seen.add(key)
            more=pair['category']=='added'
            line=dict(start=phase['open'],asset=coin,style=pair['style'],added=more,used=[])
            results.append(line)
            for method in ('baseline','expanded'):
                row=pair[method]
                change=0
                total=0
                previous=None
                for reverse in (False,True):
                    current=row['sell'if reverse else 'buy']
                    count=previous if reverse else 723662
                    tokens=['USDC']+(['WSOL']if pair['style']=='bridge'else[])+[coin]
                    if reverse:tokens.reverse()
                    when=phase['close'if reverse else 'open']
                    legs=current['legs']
                    need(len(legs)<len(tokens)and bool(current['available'])==(len(legs)==len(tokens)-1),'leg count')
                    if count is None:need(not legs and not current['available'],'no purchase')
                    for j,leg in enumerate(legs):
                        a,b=tokens[j:j+2]
                        need(leg['src']==a and leg['dst']==b and set(leg['pool'].split('-'))=={a,b},'path')
                        need(type(leg['gross'])is int and leg['gross']==count,'wrong input')
                        count=leg['received'];need(type(count)is int and count>0,'quantity')
                        if leg['method']=='extended':
                            need(method=='expanded'and 0<=leg['crossed']<=8,'illegal extension')
                            total+=1;change+=leg['crossed']
                            if more:
                                move=(when,leg['pool'],a,b,leg['gross'])
                                sig=sha256(make(leg)).hexdigest()
                                need(extra.setdefault(move,sig)==sig,'one input two results')
                                line['used'].append(list(move))
                                covered.add((when,leg['pool']))
                                touches+=1
                        else:need(leg['method']=='baseline'and leg['crossed']==0)
                    previous=count if current['available']else None
                    if previous is not None:
                        need(type(current['atoms'])is int and previous==current['atoms'],'wrong output')
                need((previous is None)==(row['cost']is None),'cost coverage')
                need(row['changes']==change and row['extra_legs']==total)
                if previous is not None:
                    need(row['cost']['before']==previous-723662,'proceeds')
            if pair['category']=='unchanged':overlap+=1
            need(more==bool(line['used']),'added path needs new proof')
    need(len(results)==report['counts']['planned']and overlap==report['counts']['unchanged'])
    freq={}
    for row in results:
        for item in row['used']:
            k=tuple(item)
            freq[k]=freq.get(k,0)+1
    return dict(on_paths=touches,unique=len(extra),pool_readings=len(covered),overlap=overlap,
       reused=touches-len(extra),largest=max(freq.values(),default=0),added_rows=[r for r in results if r['added']])

def verify():
    listed=inventory()
    pin,due,meta,base,req=query()
    report=plain(D/'Ranges.json')
    n=report['through']
    need(type(n)is int and n in (1,2)and listed==listing(n),'expected files')
    views={};ids={};stopped=req['blocked'];counts=[]
    for k in SLOTS[:2*n]:
        views[k],stopped,verified=inspect(k,due[k],pin,stopped,req,base,meta)
        ids[k]=digest(D/('view-'+k+'.json'))
        if verified is not None:counts.append(verified)
    windows=[compare.review(views[str(i)+'a'],views[str(i)+'b'])for i in range(1,n+1)]
    rows=[r for window in windows for r in window['rows']]
    summary=compare.aggregate(rows)
    rebuilt=dict(version=1,query=pin,through=n,windows=windows,counts=summary,sources=ids)
    need(make(rebuilt)==read(D/'Ranges.json'),'report reproduction')
    need(summary['planned']==n*6,'path inventory')
    need(sum(x['category']=='added'for x in rows)==summary['added'],'new evidence')
    trace(rebuilt)
    print('Verified',len(listed),'files and',len(rows),'path comparisons')
    print('Matched',summary['unchanged'],'Added',summary['added'],'Missing',summary['missing'])
    print('Public readings',len(counts),'arrays',sum(x['arrays']for x in counts))
    import test_multi,test_reprice,test_compare
    suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromModule(mod)for mod in (test_multi,test_reprice,test_compare))
    need(unittest.TextTestRunner(verbosity=0).run(suite).wasSuccessful(),'tests')
if __name__=='__main__':verify()
