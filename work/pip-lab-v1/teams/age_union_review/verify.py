"""PIP-125. Verify all staged bytes and exact edited method sets."""
from pathlib import Path
from types import SimpleNamespace
import ast,sys,runpy
HERE=Path(__file__).resolve().parent
u=SimpleNamespace(**runpy.run_path(str(HERE/'union.py')))
ROOT=u.LAB/'combined_scan/rev2'
PIN='7050752d07f8410f90dc5bb4c70fad38fc4dd90fa0138d1bb8c1fe4bd6f4ff51'
PLAN='f009ab2a5f366dcdb80f0787f0e24688794080c2a8202bfbc405918b100ac53a'
def methods(body):
    d={}
    for node in ast.parse(body).body:
        if isinstance(node,ast.ClassDef):
            for proc in node.body:
                if isinstance(proc,(ast.FunctionDef,ast.AsyncFunctionDef)):
                    d[node.name+'.'+proc.name]=ast.dump(proc)
        if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):d[node.name]=ast.dump(node)
    return d
def verify():
    u.need(u.digest(HERE/'Expected.json')==PIN and u.digest(HERE/'Preflight.json')==PLAN)
    target,pre,feed=u.expected()
    u.need(u.hash_bytes(u.enc(target))==PIN and u.hash_bytes(u.enc(pre))==PLAN)
    u.need(u.digest(ROOT/'Trial.json')==PIN and u.inventory(ROOT/'scratch')==target,'candidate files')
    u.need((ROOT/'scratch'/u.SHARED).read_bytes()==feed,'feed')
    parent,core,age=[methods((u.LAB/f/u.SHARED).read_bytes())for _,f,_ in u.SOURCES]
    actual=methods(feed)
    first={k:v for k,v in core.items() if parent.get(k)!=v}
    second={k:v for k,v in age.items() if parent.get(k)!=v}
    u.need(set(first)=={'_pool','_holder_totals','_audit'} and set(second)=={'MarketFeeds._watch_due','MarketFeeds._market'})
    u.need(actual==parent|first|second,'method body')
    u.need(pre['compared_to_rev1']==['data/direct_pools.py','data/feeds.py','data/public_context.py',
                                     'tests/test_anchor_age.py','tests/test_anchor_pressure.py'])
    result=dict(method=u.digest(HERE/'verify.py'),preflight=PLAN,trial=PIN,inputs=pre['inputs_verified'],
                candidate=len(target),live_unchanged=pre['live_files'],merged=pre['feeds'],
                core_methods=sorted(first),age_methods=sorted(second),total_methods=len(actual))
    return u.keep('Comparison.json',result),result
if __name__=='__main__':
    u.need(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.dont_write_bytecode)
    print(verify())
