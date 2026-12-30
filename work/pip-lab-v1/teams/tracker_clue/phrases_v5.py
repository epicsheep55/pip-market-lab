"""PIP-81. Run Python 3.12 -I -B -S phrases_v5.py to verify the offline label receipt."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
V4,V5 = (HERE.parents[1] / 'sol_notice' / v for v in ('v4','v5'))
SESSION,UI = 'live/session.py','dashboard/execution_notes.py'
def digest(p):
    return sha256(p.read_bytes()).hexdigest()

def stage(root,pin):
    assert digest(root/'Trial.json') == pin
    m = json.loads((root/'Trial.json').read_bytes())
    s = root/'scratch'
    py = {p.relative_to(s).as_posix():digest(p) for p in s.rglob('*.py')}
    assert py == {k:v for k,v in m.items() if k.endswith('.py')}
    assert (len(m),len(py)) == (332,278)
    return m,ast.literal_eval('{'+(root/'phrases.inc').read_text(encoding='utf-8')+'}')

def review():
    assert __debug__ and sys.version_info[:2] == (3,12)
    assert digest(HERE/'V4.json')=='f4223438291424e758ee5739324453518bf87d0cd954ba514d90b2965fb654ed'
    a,old = stage(V4,'abbc61277197e697d1ed907f42e4da63889f4f6f4d66ae4f98f0802aa0b8b37f')
    b,new = stage(V5,'110ed32b87eeb54e4fdd978476cc266c8e25111d959a9e1c33b0bb055bf5c165')
    assert a.keys()==b.keys() and {k for k in a if a[k]!=b[k]}=={SESSION,UI}
    for name in ('insert.inc','tracker.inc','test_tracker_note.py'):
        assert digest(V4/name)==digest(V5/name)
    prefix='Unexpected SOL movement (tracker '
    assert old.keys()==new.keys()=={prefix+x+')' for x in ('absent','present','increase','unchanged')}
    edits={k:[old[k],new[k]] for k in old if old[k]!=new[k]}
    assert set(edits)==set(old)-{prefix+'absent)'} and len(set(new.values()))==4
    # Compile only the two pure display paths and their static string tables.
    mem = dict(json=json,Path=Path,PreflightError=ValueError,RpcError=LookupError)
    for f in (SESSION,UI):
        before,after = ((v/'scratch'/f).read_bytes() for v in (V4,V5))
        for x,y in edits.values():
            assert before.count(x.encode())==1 and before.count(y.encode())==0
            before=before.replace(x.encode(),y.encode())
        assert before==after
        for n in ast.parse(after).body:
            if isinstance(n,ast.Assign) and isinstance(n.targets[0],ast.Name):
                name=n.targets[0].id
                if name in {'_PREPARATION_NOTICES','_BUY_CHECKS','_DAY','_BLOCKS','_PASSIVE'}:
                    mem[name]=ast.literal_eval(n.value)
            if ((isinstance(n,ast.For) and ast.unparse(n.iter)=='_BUY_CHECKS.items()') or
                (isinstance(n,ast.FunctionDef) and n.name in {'_pause_notice','_unique','last_block','linked_blocks'})):
                exec(compile(ast.Module([n],[]),f,'exec'),mem)
    counts={'accepted':0,'rejected':0}
    def check(msg,expected=None,**changes):
        row=dict(message=msg,at=99,pending=False,armed=False,blocked_ballot='x'*64,blocked_cycle=1)
        mem['_tail']=lambda _: json.dumps(row|changes).encode()
        assert mem['last_block'](Path(),100)==expected
        assert mem['linked_blocks'](Path(),100)=={('x'*64,1):expected}
        counts['accepted' if expected else 'rejected']+=1
    for k,v in new.items():
        assert list(mem['_PREPARATION_NOTICES'].values()).count(v)==1
        assert mem['_BUY_CHECKS']['route'].count(v)==1
        assert sum(xs.count(v) for xs in mem['_BUY_CHECKS'].values())==1
        pause=mem['_pause_notice']
        msg=pause(ValueError(k),'entry',pending=False)
        assert msg=='Buy skipped. '+v+'.'
        check(msg,dict(at=99,category='route',title=v,detail='Pip stopped this buy during the final checks.'))
        for patch in ({'armed':True},{'pending':True},{'pending':None},{'at':101}):
            check(msg,**patch)
        for altered in (msg[:-1],msg+' ',msg+' EXTRA',' '+msg):
            check(altered)
        for stage_name in ('entry','exit','selection','refresh','submit'):
            check(pause(ValueError(k),stage_name,pending=stage_name=='entry'))
        assert pause(ValueError(k+' EXTRA'),'entry',pending=False)=='Buy skipped. The unsigned swap could not be verified.'
        if k in edits:
            check('Buy skipped. '+old[k]+'.')
    return dict(study='PIP-81 v5 offline display review',checker=digest(Path(__file__)),
                manifests=[digest(v/'Trial.json') for v in (V4,V5)],earlier_receipt=digest(HERE/'V4.json'),
                python_files_hashed_each=278,other_entries_by_manifest_only=54,identical_entries=330,
                unchanged_preflight=b['live/preflight.py'],changed_only=[SESSION,UI],edits_per_file=edits,
                synthetic_cases_per_display_path=counts,paths=['last_block','linked_blocks'],
                unknown_text_fallback_checks=4,decision_tests_repeated=False,
                limits='The header can match despite a malformed later field. Net changes do not establish creation, payer attribution or a realized charge. Replaced historical tracker phrases no longer match. Only static source and in-memory invented examples were used.')

if __name__=='__main__':
    if not __debug__:
        raise RuntimeError('Assertions required')
    out=(json.dumps(review(),indent=2,sort_keys=True)+'\n').encode()
    p=HERE/'V5.json'
    if sys.argv[1:]==['record']:
        with p.open('xb') as f:
            f.write(out)
    assert p.read_bytes()==out
    print('Verified',digest(p))
