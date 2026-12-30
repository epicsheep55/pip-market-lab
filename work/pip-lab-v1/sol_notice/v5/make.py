"""Render separate synthetic diagnostic, never open an installed copy."""
from pathlib import Path
import sys,ast,difflib,json
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent))
from copy_trial import H,check,sha,read,save,RUNNER,replace
SOURCE=H/'v2'
BASE="e217e72f983accb875de3fd21499ea40c020a27b359e650e38e1d2a33d406db6"
def build(base=HERE):
    check(sys.version_info[:2]==(3,12)and base.is_relative_to(H))
    baseline=json.loads(read(SOURCE/'Trial.json',BASE))
    original={k:read(SOURCE/'scratch'/k,v)for k,v in baseline.items()}
    out=original.copy()
    note='dashboard/execution_notes.py';log='live/session.py';guard='live/preflight.py'
    test='tests/test_tracker_note.py'
    docs={name:read(base/name)for name in ('Plan.md','test_tracker_note.py','phrases.inc','insert.inc','tracker.inc')}
    phrases=docs['phrases.inc']
    pairs=ast.literal_eval('{'+phrases.decode()+'}')
    check(len(set(pairs.values()))==len(pairs)==4)
    check(all(t.isascii()and len(t)<100 for t in pairs.values()))
    marker=b'    "Unexpected SOL movement": "The trial swap would move unexpected SOL",\n'
    out[log]=replace(original[log],marker,marker+phrases)
    saved=b'        "The unsigned swap could not be verified",'
    items=''.join('        '+json.dumps(s)+',\n'for s in pairs.values()).encode()
    out[note]=replace(original[note],saved,items+saved)
    first=b'async def _prepare('
    line=b'        raise PreflightError(_balance_reason(message, simulated, sol, rent, cost, ending))'
    p=replace(original[guard],first,docs['tracker.inc']+b'\n\n\n'+first)
    out[guard]=replace(p,line,docs['insert.inc'])
    check(test not in original)
    out[test]=docs['test_tracker_note.py']
    tree=ast.parse(docs['tracker.inc'])
    check(len(tree.body)==1 and isinstance(tree.body[0],ast.FunctionDef))
    for n in ast.walk(tree):
        check(not isinstance(n,(ast.Await,ast.Import,ast.ImportFrom,ast.With,ast.AsyncWith,ast.Global,ast.Nonlocal)))
        if isinstance(n,ast.Call):
            check(ast.unparse(n.func) in {'enumerate','_pub','len','frozenset','Pubkey.find_program_address','bytes',
                 'str','any','positions.items','set','ancillary.index','_account','_balance_reason','list','getattr',
                 'keys.extend','keys.index','message.is_maybe_writable','range','_u'})
    delta=[]
    for k,raw in out.items():
        if raw!=original.get(k):
            check(k in (note,log,guard,test))
            compile(raw,k,'exec')
            delta+=difflib.unified_diff(original.get(k,b'').decode().splitlines(True),raw.decode().splitlines(True),'a/'+k,'b/'+k)
        save(base/'scratch'/k,raw)
    change=''.join(delta).encode()
    save(base/'offline.py',read(SOURCE/'offline.py',RUNNER))
    save(base/'Changes.diff',change)
    manifest=(json.dumps({k:sha(raw)for k,raw in out.items()},sort_keys=True,indent=2)+'\n').encode()
    info=dict(source=BASE,man=sha(manifest),files=len(out),difference=sha(change),runner=RUNNER,
              builder=sha(read(HERE/'make.py')),inputs={k:sha(raw)for k,raw in docs.items()})
    save(base/'Trial.json',manifest)
    save(base/'Study.json',(json.dumps(info,indent=2,sort_keys=True)+'\n').encode())
    print(info['files'],info['man'],info['difference'])
if __name__=='__main__':build()
