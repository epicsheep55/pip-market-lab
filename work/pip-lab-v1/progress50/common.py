"""One shared, offline computation for the progress study."""
import ast,builtins,csv,hashlib,io,json,runpy,sys
from decimal import Decimal as D
from pathlib import Path
assert sys.flags.isolated and sys.flags.no_site and sys.version_info[:2]==(3,12) and sys.dont_write_bytecode and __debug__
HERE=Path(__file__).resolve().parent
LAB=HERE.parent
PINS={
 "runs/brief29/margin/check.py": "d02bdbdb044310bda85ac31fcddd1375b86ac53badae082e0fe9552f417c8bc9",
 "runs/brief29/margin/Summary.json": "7e280940147d4a9eb04e93465fb05ef018fd767c2675f8f671aab4ddaa2e578a",
 "progress50/Plan.md": "9ed9945f20a7fcc67ca2897007cb50d34526c136e218241f082e334fc9d4d082",
 "teams/quantity_hold/Signals.csv": "85d451948be65747bd437bcad0531daaf4fda6ef87f50b7741f7e84afed93742",
 "teams/quantity_hold/Rules.json": "92e18c1a5dec7e9cabec591e5dca3ea68aea9a31ae5fcf24081502539569903e"
}
def read(p):
    assert p==p.resolve() and p.is_relative_to(LAB) and p.is_file()
    return p.read_bytes()
def sha(value):return hashlib.sha256(value).hexdigest()
def hashed(p):return sha(read(p))
def data(p):return json.loads(read(p))
def pack(x):return (json.dumps(x,sort_keys=True,indent=2,default=str,allow_nan=False)+'\n').encode()
def keep(path,body,save):
    if save:
        with path.open('xb')as f:f.write(body)
    assert read(path)==body,path.name
    return sha(body)
for src,pin in PINS.items():assert hashed(LAB/src)==pin
module=runpy.run_path(str(LAB/'runs/brief29/margin/check.py'))
v=module['v']
def offline(name,args):
    if name.startswith(('socket.','os.system','subprocess.','os.startfile')):raise RuntimeError('offline only')
sys.addaudithook(offline)
def table(rows):
    writer=io.StringIO(newline='')
    d=csv.DictWriter(writer,fieldnames=list(rows[0].keys()),lineterminator='\n')
    d.writeheader()
    d.writerows(rows)
    return writer.getvalue().encode()
ALLOWED='abs all any bool dict enumerate float int len list max min range round set sorted str sum tuple zip'.split()
def load_rule(name,digest):
    p=HERE/name/'rule.py'
    body=read(p)
    assert sha(body)==digest and len(body)<16000
    tree=ast.parse(body)
    assert len(tree.body)==1
    fn=tree.body[0]
    assert isinstance(fn,ast.FunctionDef) and fn.name=='choose' and not fn.decorator_list and [a.arg for a in fn.args.args]==['history','original'],name
    for node in ast.walk(tree):
        assert not isinstance(node,(ast.Import,ast.ImportFrom,ast.Global,ast.Nonlocal,ast.While,ast.ClassDef,ast.With,ast.Raise,ast.Try)),name
        if isinstance(node,ast.Attribute):
            assert node.attr in {'items','keys','values','append','get','count','sort','index'},(name,node.attr)
        if isinstance(node,ast.Name):assert not node.id.startswith('__')
    ns={'__builtins__':{k:getattr(builtins,k)for k in ALLOWED}}
    exec(compile(tree,str(p),'exec'),ns)
    return ns['choose']
def setup():
    res={}
    for folder in ('costs','robustness','ideas'):
        names=sorted((HERE/folder).glob('*/rule.py'))
        for p in names:
            key=p.parent.relative_to(HERE).as_posix()
            pin=hashed(p)
            fn=load_rule(key,pin)
            for slope in (0,.0001,-.0001):
                h={n:tuple(1.+i+slope*t*(i+1) for t in range(168))for i,n in enumerate(v.TICKERS)}
                for orig in (None,*v.TICKERS):
                    ans=fn(h.copy(),orig)
                    assert ans in (*v.TICKERS,None)
                    if folder!='ideas':assert ans in (None,orig)
            res[key]=pin
        print(folder,len(names))
        assert len(names)==8
    assert len(set(res.values()))==24
    return res
def payload():
    return dict(sources=PINS,shared={p:hashed(HERE/p) for p in ('common.py','score.py','nominate.py')},rules=setup())
def freeze():
    manifest=data(HERE/'Freeze.json')
    assert manifest==payload()
    return manifest
if __name__=='__main__':
    cmd,=sys.argv[1:]
    if cmd=='pre':print(len(setup()),'distinct code files')
    elif cmd=='seal':print(keep(HERE/'Freeze.json',pack(payload()),True))
    else:raise SystemExit('pre or seal')
