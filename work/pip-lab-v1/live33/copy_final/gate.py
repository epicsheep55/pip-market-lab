"""Run the receipt check of switch3 in isolation over synthetic marker states."""
from hashlib import sha256
from pathlib import Path
import ast,json,runpy,tempfile

HERE=Path(__file__).resolve().parent
PIN='371115c73934e96fd4e703ab09dcaefa5682148cc8e8e2765ba703d9c5910815'

def verify(outcomes=None):
    raw=(HERE.parent/'operator/switch3.py').read_bytes()
    assert sha256(raw).hexdigest()==PIN
    tree=ast.parse(raw)
    assert any(isinstance(i,ast.ImportFrom) and i.module=='deploy_files2' for i in tree.body)
    fn,=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='install']
    try_apply,=[n for n in ast.walk(fn) if isinstance(n,ast.Try)]
    catch,=try_apply.handlers
    a,b,c,d=catch.body
    assert [ast.unparse(x) for x in (a,c,d)]==['verify(SRC, old)','preserved()','fault = exc']
    assert ast.unparse(b)=="check(not (HERE / 'installed.json').exists(), 'ambiguous update receipt')"
    test=compile(ast.Expression(body=b.value.args[0]),'synthetic-presence-check','eval')
    if outcomes is None:
        outcomes=runpy.run_path(str(HERE/'receipts.py'))['verify']()
    root=Path(tempfile.mkdtemp(prefix='gate-',dir=HERE)).resolve()
    assert root.parent==HERE and root.name.startswith('gate-')
    marker=root/'installed.json'
    blocked=[]
    try:
        for label,facts in outcomes.items():
            if facts['handoff']=='upgraded':
                continue
            if facts['receipt']!='none':
                marker.write_bytes(b'synthetic marker')
            if not eval(test,{'__builtins__':{},'HERE':root}):
                blocked.append(label)
            marker.unlink(missing_ok=True)
    finally:
        marker.unlink(missing_ok=True)
        root.rmdir()
    assert blocked==['after_rename','readback','owner_receipt']
    return {'switch3_receipt_only_blocked':blocked,'launch':False}
if __name__=='__main__':
    print(json.dumps(verify()))
