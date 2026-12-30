"""A local count of the last check inside two reviewed public research functions.
No raw inputs, responses, values, stack, locals or communications are observed here.
"""
import sys,contextlib,datetime,hashlib,collections,json,runpy,re
from pathlib import Path
D=Path(__file__).resolve().parent
L=D.parent
O=L/'ops'
R=L/'router_clock'
SEAL='582ea55b23b35fcb8b1abdeecdfc980d771081c6a700f6932b0d270184acc7d2'
OP='76a94e81441e08cacf9dcb5576bf192c969a1ac148c0c2ed119e5f531f4eec53'
watch={('request',29):'encoding',('parse',70):'body_size',('parse',72):'json',
       ('parse',73):'object',('parse',77):'envelope',('parse',81):'summary_fields',('parse',98):'leg_fields'}
def require(b,s):
    if not b:raise ValueError(s)
def pin(path):
    require(path.is_file() and path.resolve()==path,'path')
    return hashlib.sha256(path.read_bytes()).hexdigest()
def packed(x):
    return (json.dumps(x,sort_keys=True,indent=1,allow_nan=False)+'\n').encode('ascii')
def check_original():
    require(pin(O/'read_window.py')==OP and pin(R/'Seal.json')==SEAL,'operator')
    have=json.loads((R/'Seal.json').read_bytes())['inputs']
    for key in ['contract.py','visit.py','test_contract.py','ledger.py','Measures.md','Plan.md','prices.py']:
        f=(L/'direct_hour'if key=='prices.py'else R)/key
        require(pin(f)==have[key],'source')
def pins():
    return {n:pin(D/n) for n in ('Question.md','diagnostic.py','tests.py')}
def bind():
    check_original()
    sys.path.insert(0,str(R))
    import visit,contract
    require(Path(visit.__file__)==R/'visit.py' and Path(contract.__file__)==R/'contract.py','module')
    visit.parentseal(SEAL)
    require(visit.parse is contract.parse and visit.visit.__defaults__[0] is visit.request,'reader')
    return visit,contract
@contextlib.contextmanager
def record_lines(visit,contract):
    m=sys.monitoring
    tool=3
    require(m.get_tool(tool)is None,'tool busy')
    a=visit.request.__code__
    b=contract.parse.__code__
    q=[]
    def line(code,n):
        if code is a:
            if n==16:q.append(None)
            if n==34:return
            if q:q[-1]=watch.get(('request',n),'other')
        if code is b and q:
            q[-1]=watch.get(('parse',n),'other')
    m.use_tool_id(tool,'Pip public method review')
    try:
        m.register_callback(tool,m.events.LINE,line)
        for c in (a,b):m.set_local_events(tool,c,m.events.LINE)
        yield q
    finally:
        for c in (a,b):m.set_local_events(tool,c,0)
        m.register_callback(tool,m.events.LINE,None)
        m.free_tool_id(tool)
def extract(saved,q):
    attempts=sorted((x['sent'],x['status'])for x in saved['quotes'].values()if 'sent'in x)
    if len(attempts)!=len(q)or len({t for t,k in attempts})!=len(q)or any(
            value not in set(watch.values())|{'other'}for value in q):
        return dict(available=False,format_count=sum(k=='shape'for t,k in attempts),stages=None)
    c=collections.Counter(x for x,(t,k)in zip(q,attempts,strict=True)if k=='shape')
    return dict(available=True,format_count=sum(c.values()),stages=dict(c))
def validate(k):
    require(type(k)==str and re.fullmatch(r'(?:0[2-9]|1[0-9]|2[01])15',k),'clock')
    t=datetime.datetime(2026,12,29,int(k[:2]),15,tzinfo=datetime.timezone.utc)
    require(0<=(datetime.datetime.now(datetime.timezone.utc)-t).total_seconds()<218,'window')
    return int(k[:2])
def save(dst,x):
    require(dst.parent==D and dst.resolve()==dst,'destination')
    payload=packed(x)
    with dst.open('xb')as out:out.write(payload)
    require(dst.read_bytes()==payload,'proof')
def fingerprint():
    check_original()
    return dict(files=pins(),study=SEAL,operator=OP)
def main(args):
    require(__debug__ and sys.flags.dont_write_bytecode and sys.version_info[:2]==(3,12)
             and sys.flags.isolated and sys.flags.no_site,'use isolated Python 3.12')
    f=D/'Check.json'
    if args==['freeze']:
        require(not f.exists() and datetime.datetime.now(datetime.timezone.utc)<datetime.datetime(
            2026,12,29,2,15,tzinfo=datetime.timezone.utc),'too late')
        save(f,dict(utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),pinned=fingerprint()))
        print(pin(f));return
    require(len(args) in [2,4] and args[0]in ('check','observe')and args[1]==pin(f)
        and json.loads(f.read_bytes())['pinned']==fingerprint(),'pin')
    if args[0]=='check':
        require(len(args)==2,'syntax')
        bind()
        print('offline checks valid');return
    require(len(args)==4 and args[3]=='--private-research','explicit manual measurement')
    k=args[2];i=validate(k)
    dst=D/('Stages-'+k+'.json')
    require(not dst.exists() and dst.resolve()==dst,'duplicate')
    visit,contract=bind()
    with record_lines(visit,contract) as q:
        # Same operator utility, args, seals, single window and service limits.
        sys.argv=[str(O/'read_window.py'),'route',k,'--private-research']
        runpy.run_path(sys.argv[0],run_name='__main__')
    # From here onward the original is finished. If these optional checks fail, do not retry.
    visit_path=R/('Visit-%02d.json'%i)
    d=pin(visit_path)
    mark=O/'window-receipts'/('route-'+k+'.sha256')
    require(mark.read_text('ascii').strip()==d,'no original proof')
    saved=json.loads(visit_path.read_bytes())
    require(saved['index']==i,'link')
    result=extract(saved,q)
    save(dst,dict(original=d,clock=k,seal=args[1],**result))
    print('stages',result,'pin',pin(dst))
if __name__=='__main__':main(sys.argv[1:])
