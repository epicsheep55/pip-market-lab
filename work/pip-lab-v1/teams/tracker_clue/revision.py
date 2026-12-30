"""Independent v4 regression. Synthetic branch calls and frozen controls only."""
import sys,ast,copy,hashlib,json
from pathlib import Path
from collections import Counter
HOME=Path(__file__).resolve().parent
sys.path.insert(0,str(HOME))
import probe as base,views,permutations as typed
check=base.check
V4=base.STAGE/'v4'

def isolated():
    env=base.candidate(True)
    component=ast.parse(base.data(V4/'tracker.inc'))
    fn=base.find(component,'_tracker_note')
    guard=ast.parse('def guarded(reason,owner,src,dst,route,ancillary,rows,message,tables,simulated,sol,rent,cost,ending,end,'
            'addresses,rents,sizes,created,before,mints):\n    if ending != sol - rent - cost:\n'
            +base.data(V4/'insert.inc').decode()+'\n    return None\n')
    allowed={'_pub','_u','str','bytes','len','set','list','frozenset','enumerate','any','getattr','range','_account',
             '_balance_reason','Pubkey.find_program_address','ancillary.index','keys.extend','keys.index',
             'message.is_maybe_writable','positions.items','before.get','_tracker_note','PreflightError','rows.index'}
    for tree in [component,guard]:
        check({ast.unparse(x.func) for x in ast.walk(tree) if isinstance(x,ast.Call)}<=allowed,'changed call inventory')
        check(not any(isinstance(x,(ast.Import,ast.ImportFrom,ast.Await,ast.Yield,ast.Global,ast.Nonlocal)) for x in ast.walk(tree)))
    exec(compile(ast.Module(body=[fn,base.find(guard,'guarded')],type_ignores=[]),'fourth-trial','exec'),env)
    return env,fn,base.block(base.find(guard,'guarded'))

def accounts(q):
    wrapped=q['quote']=='wrapped'
    width=170 if q['program_variant']=='extended' else 165
    prior=[{'lamports':base.S},{'lamports':317},None,{'lamports':497} if wrapped else None]
    before={'USD':317}
    if wrapped:before['wrapped']=497
    address=q.get('addresses',[base.OWNER,'other','setup','aux' if wrapped else 'unused'])
    info=dict(initial=prior,addresses=address,rents={width:base.R},sizes={'asset':width},created={'asset'},
              before=before,mints=('USD','asset','wrapped'))
    return info

def classify(q,env):
    """Use the unmodified candidate insertion with per-token preflight context."""
    info=q.get('context') or accounts(q)
    env.update(_pub=typed.Key,Pubkey=typed.SymbolicResolver)
    core=env.copy()
    def check_lookup(message,tables,claimed):
        # A deliberately repeated fixture object must not acquire a second wrapper.
        for entry in tables:
            if isinstance(entry.key.value,typed.Key):entry.key=entry.key.value
        return env['_check_loaded'](message,tables,claimed)
    core['_check_loaded']=check_lookup
    def with_context(*args):
        args[6][:4]=info['initial']
        return env['guarded'](*args,*(info[k] for k in ['addresses','rents','sizes','created','before','mints']))
    core['guarded']=with_context
    return typed.typed_dispatch(core,q)

def earlier(env):
    cases,answers=base.cases()
    counts=Counter()
    for name,q in cases.items():
        intended=answers[name]
        if intended in ('tracker increase','tracker unchanged'):q=views.enrich(q)
        if name=='interleaved-read decoy':intended='more'
        decision=classify(q,env)
        check(decision==intended,(name,decision,intended))
        counts[decision]+=1
    return dict(counts)

def regression():
    env,fn,guard=isolated()
    call=lambda q:classify(q,env)
    return dict(original=earlier(env),simultaneous=views.exercise(call,True),typed=typed.exercise(call,True))


def owner_case(loaded,bridge,program,existing,unchanged):
    original=base.fixture(wrapped=bridge!='outside',growth=0 if unchanged else base.X)
    original['program_variant']=program
    q=typed.reindex(views.enrich(original),('aux','other',base.TARGET,'setup'),loaded)
    ctx=accounts(q)
    sim=q['sim']
    at,_=views.positions(q)
    before,after=sim['preBalances'],sim['postBalances']
    minted=170 if program=='extended' else 165
    initial=[base.S,317,415 if existing else 0,497 if bridge=='present' else 0]
    deposits=[0,0,0 if existing else (249 if minted==170 else 210),210 if bridge=='new' else 0]
    q['rent']=sum(deposits)
    q['end']=base.S-q['fee']-q['rent']-base.X
    ctx['initial']=[dict(lamports=v) if v else None for v in initial]
    ctx['created']=set()
    ctx['sizes']={}
    ctx['rents']={}
    ctx['before']={}
    for i,key in enumerate(q['addresses']):
        if key not in at:continue
        begin=initial[i]
        finish=q['end'] if not i else begin+deposits[i]
        before[at[key]]=begin
        after[at[key]]=finish
        sim['accounts'][i]=dict(lamports=finish)
        if not i:continue
        mint=ctx['mints'][i-1]
        if begin:ctx['before'][mint]=begin
        else:
            width=minted if i==2 else 165
            ctx['created'].add(mint)
            ctx['sizes'][mint]=width
            ctx['rents'][width]=finish
    q['context']=ctx
    check(sum(before)-sum(after)==q['fee'] and not views.quality(q))
    return q

def owner_controls(env):
    from itertools import product
    totals=Counter()
    for spec in product((False,True),('outside','present','new'),('plain','extended'),(False,True),(False,True)):
        q=owner_case(*spec)
        status='tracker unchanged' if spec[-1] else 'tracker increase'
        def run(label,candidate,intended='more'):
            prior=copy.deepcopy(candidate)
            observed=classify(candidate,env)
            check(observed==intended,(label,observed,intended))
            check(prior==candidate,'input mutation')
            totals[label]+=1
        run('coherent deposit configuration',q,status)
        at,_=views.positions(q)
        for i,key in enumerate(q['addresses'][1:],start=1):
            if key not in at:continue
            for value in [0,1,True,1.0,None,-1,2**64]:
                alt=copy.deepcopy(q)
                alt['context']['initial'][i]={'lamports':value}
                run('earlier absent vs invalid or changed prior',alt)
            missing=copy.deepcopy(q)
            missing['addresses'][i]='not-in-message'
            run('required address missing',missing)
            if q['context']['initial'][i] is not None:
                alt=copy.deepcopy(q)
                alt['context']['initial'][i]=None
                run('funded prior relabeled absent',alt)
            elif spec[1]=='new' and i==3:
                alt=copy.deepcopy(q)
                alt['sim']['preBalances'][at[key]]=1
                alt['sim']['preBalances'][at['pool']]-=1
                run('earlier absent but funded at trial',alt)
        # Both token readings match their returned rows, and the total setup amount still agrees.
        # Move one modeled unit between roles to test each expectation independently.
        for first,second in [(1,2)]+([(2,3),(3,1)] if spec[1]!='outside' else []):
            for step in (1,-1):
                test=copy.deepcopy(q)
                for i,change in [(first,step),(second,-step)]:
                    test['sim']['postBalances'][at[test['addresses'][i]]]+=change
                    test['sim']['accounts'][i]['lamports']+=change
                check(not views.quality(test))
                run('opposite per-account errors',test)
        bad=copy.deepcopy(q)
        bad['addresses'][2]=bad['addresses'][1]
        run('aliased monitored keys',bad)
        test=copy.deepcopy(q)
        test['rent']+=1
        test['end']-=1
        test['sim']['accounts'][0]['lamports']-=1
        test['sim']['postBalances'][0]-=1
        test['sim']['postBalances'][at['pool']]+=1
        check(not views.quality(test))
        run('total estimate inconsistent',test)
        # Non-owner writable changes can reproduce an identical increase. This proves no source.
        trial=copy.deepcopy(q)
        trial['sim']['postBalances'][at['side-write']]-=base.X
        trial['sim']['postBalances'][at['pool']]+=base.X
        check(not views.quality(trial))
        run('other writable movements remain unattributed',trial,status)
    return dict(totals)


V4_MANIFEST='abbc61277197e697d1ed907f42e4da63889f4f6f4d66ae4f98f0802aa0b8b37f'
V4_STUDY='f471cbbc0b8fa7d85fe5b2540411d1c0871b7abce943495070137aa115aa4a5c'

def named(module,key):
    hit=[node.value for node in module.body if isinstance(node,ast.Assign) and
        isinstance(node.targets[0],ast.Name) and node.targets[0].id==key]
    check(len(hit)==1)
    return ast.literal_eval(hit[0])

def sealed():
    import difflib
    baseline=base.source_checks()
    check(base.sha(V4/'Trial.json')==V4_MANIFEST and base.sha(V4/'Study.json')==V4_STUDY)
    design=json.loads(base.data(V4/'Study.json'))
    check(design['man']==V4_MANIFEST and design['files']==332)
    for file,pin in design['inputs'].items():check(base.sha(V4/file)==pin)
    check(base.sha(V4/'make.py')==design['builder'] and base.sha(V4/'offline.py')==design['runner'])
    prior=json.loads(base.data(base.CANDIDATE/'Trial.json'))
    index=json.loads(base.data(V4/'Trial.json'))
    changed={name for name in prior if prior[name]!=index[name]}
    check(set(index)==set(prior) and changed=={base.PRE,'tests/test_tracker_note.py'})
    scratch=V4/'scratch'
    paths={p.relative_to(scratch).as_posix() for p in scratch.glob('**/*.py')}
    check(paths=={k for k in index if k.endswith('.py')})
    for name in paths:check(base.sha(scratch/name)==index[name])
    lines=[]
    for name in baseline['changed']:
        source=base.CONTROL/name
        earlier=base.data(source) if source.exists() else b''
        lines.extend(difflib.unified_diff(earlier.decode().splitlines(True),base.data(scratch/name).decode().splitlines(True),
                                         'a/'+name,'b/'+name))
    diff=V4/'Changes.diff'
    check(diff.read_bytes()==''.join(lines).encode() and hashlib.sha256(diff.read_bytes()).hexdigest()==design['difference'])
    env,fn,guard=isolated()
    restored=ast.parse(base.data(scratch/base.PRE))
    helper=base.find(restored,'_tracker_note')
    check(base.tree_eq(fn,helper))
    restored.body.remove(helper)
    branch=base.block(base.find(restored,'_prepare'))
    check(base.tree_eq(guard,branch))
    original=ast.parse(base.data(base.CONTROL/base.PRE))
    branch.body=base.block(base.find(original,'_prepare')).body
    check(base.tree_eq(restored,original),'unexpected v4 difference')
    known=ast.literal_eval('{'+base.data(V4/'phrases.inc').decode()+'}')
    check(base.data(V4/'phrases.inc')==base.data(base.CANDIDATE/'phrases.inc'))
    notices=ast.parse(base.data(scratch/'live/session.py'))
    dashboard=ast.parse(base.data(scratch/'dashboard/execution_notes.py'))
    allowed=named(dashboard,'_BUY_CHECKS')['route']
    notice_map=named(notices,'_PREPARATION_NOTICES')
    check(all(notice_map[k]==v and allowed.count(v)==1 for k,v in known.items()))
    env_notice={'_PREPARATION_NOTICES':notice_map,'_RPC_NOTICES':{},
        'PreflightError':env['PreflightError'],'RpcError':type('SyntheticError',(Exception,),{})}
    exec(compile(ast.Module(body=[base.find(notices,'_pause_notice')],type_ignores=[]),'fixed-notices','exec'),env_notice)
    count=0
    for code,value in known.items():
        for stage in ['entry','exit','submit','refresh','selection','fictional-551']:
            for pending in [True,False]:
                display=env_notice['_pause_notice'](env['PreflightError'](code),stage,pending=pending)
                if stage in ('entry','exit','selection','fictional-551') and not pending:
                    check(value in display)
                else:check(value not in display)
                check('fictional' not in display and not any(c.isdigit() for c in display))
                count+=1
        for message in [code+'fictional-551',code+' ',code+'\n',code.lower(),None]:
            display=env_notice['_pause_notice'](env['PreflightError'](message),'entry',pending=False)
            check(value not in display and 'fictional' not in display)
            count+=1
    return dict(manifest=V4_MANIFEST,design=V4_STUDY,files=len(index),python_sources=len(paths),
                changes_from_v3=sorted(changed),patch=design['difference'],fixed_notice_checks=count,
                original_preflight_restored=True,unchanged_label_count=len(known))

def failures():
    env,_,_=isolated()
    results=Counter()
    original=env['_tracker_note']
    try:
        for error in [ValueError,IndexError,TypeError,AttributeError,KeyError,RuntimeError,env['PreflightError']]:
            entered=[]
            def artificial(*args):
                entered.append(True)
                raise error('fictional-failure')
            env['_tracker_note']=artificial
            for q,reason in [(base.fixture(),'more'),(base.fixture(extra=-1),'less'),
                             (base.fixture(shift=1),'both'),(base.fixture(shift=base.X),'comparison equal'),
                             (base.fixture(extra=0),'comparison equal')]:
                check(classify(q,env)==reason)
                results['no_failure_path' if reason=='comparison equal' else 'original_refusal']+=1
            check(len(entered)==3)
    finally:
        env['_tracker_note']=original
    return dict(results)

def run():
    check(sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    stage=sealed()
    summary=regression()
    costs=owner_controls(isolated()[0])
    baseline_steps=sum(summary['original'].values())
    tests=baseline_steps+sum(summary['simultaneous']['conditions'].values())+sum(summary['typed'].values())+sum(costs.values())
    check(tests==4153)
    check(base.sha(HOME/'V3.json')==views.V3 and
        base.sha(HOME/'Views.json')=='19df38bbebfaf2a9d792a5a022ead614097c65059e533876c848ec03c3dc6443' and
        base.sha(HOME/'Typed.json')=='45ed1d81d1750e43ad0e683a910b0240c0036306fbd8218451e0fe720a58e08a')
    return dict(synthetic_only=True,standalone=True,prior_cases_adapted_with_owner_views=True,staged=stage,
        tests_in_overlapping_suites=tests,owner_checks=costs,control=summary,exceptions=failures(),
        evidence_hashes={k:base.sha(HOME/k) for k in ('Plan.md','clue.py','probe.py','views.py','permutations.py',
                                                       'revision.py','V3.json','Views.json','Typed.json')})

if __name__=='__main__':
    check(sys.argv[1:] in (['record'],['check'],['verify']))
    out=run()
    packet=(json.dumps(out,allow_nan=False,sort_keys=True,indent=2)+'\n').encode()
    path=HOME/'V4.json'
    if sys.argv[1]=='record':
        with path.open('xb') as f:f.write(packet)
    if sys.argv[1]!='check':check(base.data(path)==packet,'v4 evidence changed')
    print(out['tests_in_overlapping_suites'],out['staged'],out['exceptions'])
    print(hashlib.sha256(packet).hexdigest())

