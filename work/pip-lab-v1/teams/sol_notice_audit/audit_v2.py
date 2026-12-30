"""PIP-77 dashboard integration. Exact static deltas and in-memory fictional rows only."""
import ast,difflib,hashlib,json,sys,types
from collections import Counter
from pathlib import Path

HERE=Path(__file__).resolve().parent
V1HASH='c77ec89e2decdc9173ac9bb1935580b8e4292a05c26d6c9e93047d694b896fda'
V2PIN='d9e94b5cc9f804d68b9b63ee30f70806d13d9c4fca12820bb1cef035e84bb56a'
V1TRIAL='40876a584c777e531ff35e515cb0a15b50ed8c0f4b13002769776f27dba26622'
source=(HERE/'audit.py').read_bytes()
if hashlib.sha256(source).hexdigest()!=V1HASH: raise ValueError('initial verifier changed')
old=types.ModuleType('initial_auditor')
old.__file__=str(HERE/'audit.py')
exec(compile(source,old.__file__,'exec'),vars(old))
require=old.require
read=old.read
C=old.CAND/'v2'
V2=C/'scratch'
NOTE='dashboard/execution_notes.py'
NEW_LESS='Trial SOL ended above the estimate despite the same starting balance'
PHRASES=old.TEXT|{'less':NEW_LESS}
LEGACY='The unsigned swap could not be verified'
DETAIL='Pip stopped this buy during the final checks.'
checks=Counter()

def static():
    doc=old.strict_json(read(C/'Study.json',V2PIN))
    require(set(doc)=={'source','source_script','patch','manifest'} and doc['source']==V1TRIAL)
    read(old.CAND/'display_trial.py',doc['source_script'])
    a=old.strict_json(read(old.CAND/'Trial.json',doc['source']))
    b=old.strict_json(read(C/'Trial.json',doc['manifest']))
    require(set(a)==set(b) and len(a)==331)
    changed=[k for k in a if a[k]!=b[k]]
    require(set(changed)=={NOTE,old.SES})
    for root,manifest in [(old.NEW,a),(V2,b)]:
        python={n for n in manifest if n.endswith('.py')}
        require(python=={p.relative_to(root).as_posix() for p in root.glob('**/*.py')})
        for filename in sorted(python): read(root/filename,manifest[filename])
    require(read(C/'offline.py')==read(old.CAND/'offline.py'))
    diff=[]
    for name in sorted(changed):
        prior=read(old.NEW/name).decode()
        current=read(V2/name).decode()
        if name==old.SES:
            require(prior.count(old.TEXT['less'])==1)
            require(current==prior.replace(old.TEXT['less'],NEW_LESS),'unrelated session change')
        else:
            marker='        "'+LEGACY+'",'
            additions=''.join('        "'+label+'",\n' for label in PHRASES.values())
            require(prior.count(marker)==1 and current==prior.replace(marker,additions+marker),'dashboard has other changes')
        diff.extend(difflib.unified_diff(prior.splitlines(True),current.splitlines(True),'a/'+name,'b/'+name))
    require(''.join(diff).encode()==read(C/'Since-initial.diff',doc['patch']))
    require(read(V2/old.PRE)==read(old.NEW/old.PRE))
    return dict(method=V2PIN,initial_trial=doc['source'],revised_trial=doc['manifest'],patch=doc['patch'],
                generation_script=doc['source_script'],python_files_per_copy=len(python),unchanged_manifest_entries=len(a)-len(changed),
                changed=sorted(changed),preflight_identical=True)

class Memory:
    def __truediv__(self,ignored):return self

def dashboard(root):
    # The on-disk tail reader, imports, services and application are deliberately excluded.
    token=Memory()
    memory=types.SimpleNamespace(data=b'')
    def fictional_rows(request):
        require(request is token)
        return memory.data
    scope={'_tail':fictional_rows,'json':json}
    provider=ast.parse(read(root/'live/provider_notice.py'))
    body=old.statements('from __future__ import annotations')+provider.body
    code=ast.parse(read(root/NOTE))
    body.extend(x for x in code.body if isinstance(x,(ast.Assign,ast.For)) or
                isinstance(x,ast.FunctionDef) and x.name in {'last_block','linked_blocks','_unique'})
    require(not any(isinstance(x,(ast.Import,ast.ImportFrom)) for node in body[1:] for x in ast.walk(node)))
    unit=ast.Module(body=body,type_ignores=[])
    exec(compile(unit,'memory-only-notices','exec'),scope)
    require(scope['_tail'] is fictional_rows)
    def read_rows(raw):
        memory.data=raw
        return scope['last_block'](token,100000),scope['linked_blocks'](token,100000)
    return scope['_BLOCKS'],read_rows

def row_bytes(record):
    return (json.dumps(record,allow_nan=False,separators=(',',':'))+'\n').encode()

def tests():
    before,prior=dashboard(old.NEW)
    after,trial=dashboard(V2)
    v1=old.isolated(old.NEW)
    v2=old.isolated(V2)
    keys={'Buy skipped. '+title+'.':('route',title,DETAIL) for title in PHRASES.values()}
    require(set(after)-set(before)==set(keys) and len(keys)==6 and after==before|keys,'exact table difference')
    require('Buy skipped. '+old.TEXT['less']+'.' not in after,'outdated phrase retained')
    marker='FICTIONAL-PRIVACY-CHECK'
    index=('Z'*64,7)
    for k,title in PHRASES.items():
        reason=old.BASE+' ('+k+')'
        actual=v2['_pause_notice'](v2['PreflightError'](reason),'entry',pending=False)
        require(actual=='Buy skipped. '+title+'.')
        prior_message=v1['_pause_notice'](v1['PreflightError'](reason),'entry',pending=False)
        data=dict(at=99980,message=actual,armed=False,pending=False,blocked_ballot=index[0],blocked_cycle=index[1],
                  untrusted=marker,reason=marker,extra=[marker])
        expected=dict(at=99980,category='route',title=title,detail=DETAIL)
        missing,old_index=prior(row_bytes(data|dict(message=prior_message)))
        require(missing is None and old_index.get(index) is None,'original omission')
        checks['v1_missing']+=1
        last,linked=trial(row_bytes(data))
        require(last==expected and linked=={index:expected} and marker not in repr((last,linked)))
        checks['v2_fixed_outputs']+=1
        unlinked={key:v for key,v in data.items() if key not in ('blocked_ballot','blocked_cycle')}
        require(trial(row_bytes(unlinked))==(expected,{}))
        checks['unlinked_stays_unlinked']+=1
        mistyped=[actual+' ',actual[:-1],actual+'.',actual.upper(),' '+actual,actual+'\n'+marker,
                  actual.replace(' ','\t',1),actual.replace(' ',chr(160),1),actual+marker,marker+actual,
                  marker,reason,title,None,True,{},[]]
        for message in mistyped:
            observed,results=trial(row_bytes(data|dict(message=message)))
            require(observed is None and results.get(index) is None and marker not in repr(results))
            checks['altered_discarded']+=1
        for extra in [dict(armed=True),dict(armed=0),dict(pending=True),dict(pending=0),dict(at=True),
                      dict(at=100001),dict(at=13600),dict(at=-1)]:
            out,results=trial(row_bytes(data|extra))
            require(out is None and results.get(index) is None)
            checks['state_or_age_rejected']+=1
        for stage,pending in [('entry',True),('exit',False),('selection',False),('submit',False),
                              ('submit',True),('refresh',False),(marker,False)]:
            display=v2['_pause_notice'](v2['PreflightError'](reason),stage,pending=pending)
            out,results=trial(row_bytes(data|dict(message=display)))
            require(out is None and results.get(index) is None and marker not in display)
            checks['other_stage_not_a_buy']+=1
        # Duplicate linkage must not associate one vote with multiple earlier notices.
        overlapping=row_bytes(data)+row_bytes(data)
        require(trial(overlapping)==(expected,{index:None}))
        checks['duplicate_link_rejected']+=1
        row=row_bytes(data)
        for broken in [b'{"message":"x",'+row[1:],b'{',row_bytes(data|dict(extra=marker*100))]:
            out,results=trial(broken)
            require(out is None and results=={})
            checks['malformed_rejected']+=1
        unknown=row_bytes(dict(at=99981,message=marker,armed=False,pending=False))
        require(trial(row+unknown)==(None,{index:expected}))
        checks['unknown_latest_suppresses_display']+=1
    return dict(allowlist_before=len(before),allowlist_after=len(after),results=dict(checks))

def run():
    require(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    sys.addaudithook(old.deny_io)
    checks.clear()
    study=static()
    cases=tests()
    require(study==static())
    return dict(synthetic_only=True,network_requests=0,app_imports=0,real_rows_read=0,study=study,
                verifier=old.digest(read(HERE/'audit_v2.py')),initial_verifier=V1HASH,**cases)

if __name__=='__main__':
    require(sys.argv[1:] in (['record'],['verify'],['check']))
    outcome=run()
    packet=(json.dumps(outcome,allow_nan=False,sort_keys=True,indent=2)+'\n').encode()
    path=HERE/'Display.json'
    if sys.argv[1]=='record':
        with path.open('xb') as f:f.write(packet)
    if sys.argv[1]!='check':require(read(path)==packet,'receipt differs')
    print(outcome['results'])
    print('SHA-256',old.digest(packet))

