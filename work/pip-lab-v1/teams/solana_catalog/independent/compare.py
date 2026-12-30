"""Read the pinned synthetic expectations, call only offline APIs and verify outputs."""
from pathlib import Path
import json, sys, re, time, datetime
from decimal import Decimal
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from seal import confirm,enc,sha,need
from fixtures import challenges,Fact
from pages import pages,times,full,BASE,RID,RID2,CURSOR

PIN='50f794eaefdd2d4976c76d0904eabbb79906999d873699cc291966d377fd082f'
CHECKS={}
ERR=[]
blocked=[]
def forbid(event,args):
    if event.startswith(('socket.', 'subprocess.', 'os.system', 'webbrowser.')):
        blocked.append(event)
        raise RuntimeError('external access forbidden')
sys.addaudithook(forbid)

def check(name,v):
    need(name not in CHECKS)
    CHECKS[name]=bool(v)
    if not v:ERR.append(name)

def verify_result(o,e):
    for key in ('rows','eligible_pools','unique_bases'):
        if type(o[key])is not int or o[key]!=e[key]:return False
    if o['eligible_to_trade']is not False or type(o['approved'])is not int or o['approved']!=0:return False
    if type(o['missing_evidence'])is not list or len(o['missing_evidence'])<3:return False
    if any(type(n)is not int or n<0 for n in o['excluded'].values()):return False
    if sum(o['excluded'].values())+o['eligible_pools']!=o['rows']:return False
    if sum(o['quotes'].values())!=o['unique_bases']:return False
    if o['other_pools_for_same_base']!=o['eligible_pools']-o['unique_bases']:return False
    if len(o['shortlist'])!=len(e['shortlist']):return False
    if o['reported_time_unknown']!=e['unique_bases']:return False
    for actual,truth in zip(o['shortlist'],e['shortlist']):
        for k,v in truth.items():
            if isinstance(v,Decimal):
                if type(actual[k])is not str or Decimal(actual[k])!=v:return False
            elif actual[k]!=v:return False
        if actual['observation_ms']is not None:return False
    enc(o)
    return True

def rows_suite(screen):
    for name,rr,truth in challenges():
        try:
            v=verify_result(screen(rr,BASE),truth)
        except Exception as e:
            v=False
            name+='_'+type(e).__name__
        check('rows_'+name,v)

def verify_transport(visit,screen):
    for name,data,old,want in pages():
        try:
            rid,rr,cur=visit.parse(data,BASE,old)
            status=(rid,len(rr),cur)
        except ValueError:status=None
        except Exception as exc:status=type(exc).__name__
        check('page_'+name,status==want)
    for name,d,a,s,r,want in times():
        try:t=visit.date_ms(d,a,s,r)
        except ValueError:t=None
        except Exception as exc:t=type(exc).__name__
        check('date_'+name,t==want)
    (x,y),truth=full()
    r1,rows1,c=visit.parse(x,BASE)
    r2,rows2,c2=visit.parse(y,BASE+3000,c)
    check('pair_first',r1==RID and len(rows1)==1000 and c==CURSOR)
    check('pair_second',r2==RID2 and len(rows2)==1000 and c2 is None)
    result=screen(rows1+rows2,BASE+3000)
    check('pair_combined',verify_result(result,truth))
    return {k:result[k]for k in ('rows','eligible_pools','unique_bases','mints_with_shared_symbol','reported_time_unknown','approved')}

def run(transport):
    need(confirm()==PIN)
    sys.path.insert(0,str(HERE.parent))
    import screen
    files=[Path(__file__),Path(screen.__file__),HERE.parent/'Plan.md']
    if transport:
        import visit
        files.append(Path(visit.__file__))
    before={p.name:sha(p.read_bytes())for p in files}
    rows_suite(screen.screen)
    extra=None
    if transport:extra=verify_transport(visit,screen.screen)
    need(not blocked)
    need(before=={p.name:sha(p.read_bytes())for p in files})
    return {'source':before,'pin':PIN,'synthetic':True,'external_calls':0,'combined':extra,
            'checks':len(CHECKS),'results':sha(enc(CHECKS)),'differences':len(ERR),'failed':ERR}

if __name__=='__main__':
    need(sys.flags.isolated and sys.flags.no_site and __debug__ and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    stage,file=sys.argv[1:]
    need(stage in ('screen','full')and re.fullmatch(r'[A-Za-z0-9_-]+\.json',file))
    report=run(stage=='full')
    b=enc(report)
    p=HERE/file
    if not p.exists():
        with p.open('xb') as out:out.write(b)
    need(p.read_bytes()==b)
    print(report['checks'],report['differences'],ERR[:15],sha(b))
    need(not ERR)
