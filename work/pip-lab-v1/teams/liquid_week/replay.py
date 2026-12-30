"""PIP-222. Run once from published seals or verify all derived bytes offline."""
import csv,datetime,io,json,re,sys,subprocess
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from market import *
from engine import *
from stats import month_rows,cuts,risk,contributions,limits,validate_paths
FILES=('Protocol.json','Plan.md','Bound.md','Interface.md','freeze_method.py','engine.py','market.py','stats.py','replay.py','test.py')

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()

def enc(doc):
    return (json.dumps(doc,sort_keys=True,indent=2,allow_nan=False,default=str)+'\n').encode('ascii')

def emit(file,data,save=True):
    p=ROOT/file
    require(p.resolve()==p and p.parent==ROOT and p.name==file,'internal output only')
    if save:
        with p.open('xb')as o:o.write(data)
    require(load_blob(p)==data,'mismatch '+file)
    return digest(data)

def table(header,records):
    f=io.StringIO(newline='')
    w=csv.writer(f,lineterminator='\n')
    w.writerow(header)
    for r in records:
        if isinstance(r,dict):
            require(list(r)==list(header),'fields')
            r=list(r.values())
        require(len(r)==len(header),'width')
        w.writerow(r)
    return f.getvalue().encode('ascii')

def objects(rows):
    return table(list(rows[0]),rows)

def pins():
    valid_method()
    return {f:digest(load_blob(ROOT/f))for f in FILES}

def seal():
    validated_blobs()
    h=pins()
    tests=subprocess.run([sys.executable,'-B','-I','-S',str(ROOT/'test.py')],capture_output=True,check=True)
    require(h==pins(),'changed source')
    print('Seal.json',emit('Seal.json',enc(dict(utc=now(),pins=h,manifest=PIN,tests=tests.stderr.decode('ascii')))))

def verify(first,second):
    def authentic(p,pin):
        b=load_blob(p)
        require(digest(b)==pin,'receipt '+p.name)
        return json.loads(b)
    own=authentic(ROOT/'Seal.json',first)
    require(own['pins']==pins()and own['manifest']==PIN,'seal mismatch')
    authentic(ROOT/'independent'/'Seal.json',second)

def compute(tape,minimum):
    weekly_obs={};ranges=[];medians=[]
    for k,(start,stop) in WINDOWS.items():
        for d in weekly(start,stop):
            ob=record(tape,d)
            weekly_obs[d]=ob
            ranges.append(limits(d,k,ob))
            for n in NAMES:
                r=ob.ratio[n]
                medians.append(dict(window=k,day=d,name=n,lower_2=ob.lower[n],upper_2=ob.upper[n],
                                    midpoint_4=ob.mid4[n],relative_n=r.numerator,relative_d=r.denominator))
    books={};stages={};months=[]
    for k in WINDOWS:
        for bp in (20,50):
            key=k+'/'+str(bp)+'/'
            for m in ('liquid','matched','all','mid','hold','drop','skip','low','pay'):
                if m in ('drop','skip'):
                    remove,miss=removals(books[key+'liquid'])
                name=key+m
                path=Book(name,tape,minimum,weekly_obs,remove if m=='drop'else '',miss if m=='skip'else '').run()
                books[name]=path
                ledger=month_rows(path)
                months.extend(ledger)
                stages[name]=list(cuts(ledger))
    out={'Summary.csv':table(Summary._fields,[b.summary for b in books.values()]),
         'Monthly.csv':objects(months),'Checkpoints.csv':objects([x for a in stages.values()for x in a]),
         'Risk.csv':objects([risk(b)for b in books.values()]),
         'Assets.csv':objects([a for b in books.values()for a in contributions(b)]),
         'Decision.csv':objects(validate_paths(books,stages)),'Bounds.csv':objects(ranges),'Inputs.csv':objects(medians)}
    for file,cls,prop in [('Daily.csv',Daily,'days'),('Sales.csv',Sale,'sales'),
                          ('Weekly.csv',Weekly,'schedule'),('Denials.csv',Denied,'denied')]:
        out[file]=table(cls._fields,[item for book in books.values()for item in getattr(book,prop)])
    require(len(books)==36 and len(months)==18*(48+35),'case matrix')
    return out

def run(save,first,second):
    verify(first,second)
    state=dict(lead=first,other=second,manifest=PIN)
    if save:print('Started.json',emit('Started.json',enc(dict(utc=now(),**state))))
    started=json.loads(load_blob(ROOT/'Started.json'))
    require({k:started[k]for k in state}==state,'start receipt')
    try:
        out=compute(*read())
    except Blocked as exc:
        if save:print('Blocked.json',emit('Blocked.json',enc(dict(error=exc.spec,**state))))
        raise
    verify(first,second)
    state.update(files={f:emit(f,b,save)for f,b in out.items()},start=started['utc'])
    print('Receipt.json',emit('Receipt.json',enc(state),save))
    print(out['Decision.csv'].decode('ascii').rstrip())

if __name__=='__main__':
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2]==(3,12) and __debug__,'isolated 3.12')
    if sys.argv[1:]==['seal']:seal()
    elif len(sys.argv)==4 and sys.argv[1]in ('score','check'):
        run(sys.argv[1]=='score',*sys.argv[2:])
    else:raise SystemExit('seal or score/check followed by the two digests')
