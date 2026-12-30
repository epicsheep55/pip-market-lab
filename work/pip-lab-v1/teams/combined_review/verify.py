"""Recheck all three independent inputs and the complete candidate against the saved expectation."""
import runpy,sys,ast
from pathlib import Path
from types import SimpleNamespace
HERE=Path(__file__).resolve().parent
u=SimpleNamespace(**runpy.run_path(str(HERE/'union.py')))
PIN='5db44fdcb64d1d2da56e386635ba6a778dd184ae9144891abc169e58eaae07a2'
PLAN='5be60b6b4b1e75492438b15e53458c58164f8106b2c7441bcaa2a28cab7f6596'
ROOT=u.LAB/'combined_scan'/'rev1'
def definitions(body):
    out={}
    for node in ast.parse(body).body:
        if isinstance(node,ast.ClassDef):
            for sub in node.body:
                if isinstance(sub,(ast.FunctionDef,ast.AsyncFunctionDef)):
                    out[node.name+'.'+sub.name]=ast.dump(sub)
        elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):
            out[node.name]=ast.dump(node)
    return out
def verify():
    u.need(u.digest(HERE/'Expected.json')==PIN and u.digest(HERE/'Preflight.json')==PLAN)
    exp,pre,feed=u.expected()
    u.need(u.hash_bytes(u.enc(exp))==PIN and u.hash_bytes(u.enc(pre))==PLAN)
    u.need(u.digest(ROOT/'Trial.json')==PIN)
    trial=ROOT/'scratch'
    actual=u.inventory(trial)
    u.need(actual==exp,'candidate inventory')
    u.need((trial/u.SHARED).read_bytes()==feed,'shared-file bytes')
    versions=[definitions((u.LAB/folder/u.SHARED).read_bytes()) for _,folder,_ in u.SOURCES]
    combined=definitions(feed)
    base,pool,discovery=versions
    by_branch=[[k for k in variant if variant[k]!=base.get(k)]for variant in (pool,discovery)]
    u.need(set(by_branch[0])=={'_pool','_holder_totals','_audit'})
    u.need(set(by_branch[1])=={'MarketFeeds._market'})
    target={**pool,**{key:discovery[key] for key in by_branch[1]}}
    u.need(target==combined,'combined method mismatch')
    prod=[name for name in pre['compared_to_pool']if not name.startswith('tests/')]
    u.need(prod==['data/feeds.py','data/public_context.py'])
    receipt=dict(method=u.digest(HERE/'verify.py'),manifest=PIN,preflight=PLAN,inputs_verified=pre['inputs_verified'],
                 files=len(actual),live_unchanged=pre['live_files'],prod_delta_from_review=prod,
                 shared_hash=pre['feeds'],parsed_functions=len(combined),pool_edits=by_branch[0],discovery_edits=by_branch[1])
    return u.keep('Comparison.json',receipt),receipt
if __name__=='__main__':
    u.need(sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2]==(3,12))
    print(verify())
