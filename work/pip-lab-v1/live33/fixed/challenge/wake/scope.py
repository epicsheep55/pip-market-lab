"""Compare exact file membership, code placement and unchanged branches."""
import ast
from hashlib import sha256
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]/'operator'
PINS={'trial03':'0cd31789e02ca0b91632ead1fa7fa9c918ba423d8d8a282d56f06716bb5f11c6',
      'trial04':'7a44529f316da0eff425c6e18678a4247f873781fe2b56b9747586b1655cef7e'}
READER='data/entry_quotes.py'
TEST='tests/test_reference_wake.py'

def tree(name):
    raw=(ROOT/(name+'.json')).read_bytes()
    assert sha256(raw).hexdigest()==PINS[name]
    expected=json.loads(raw)
    source=ROOT/name
    actual={}
    for path in source.rglob('*'):
        assert path.resolve().is_relative_to(source)
        if path.is_file():
            actual[path.relative_to(source).as_posix()]=sha256(path.read_bytes()).hexdigest()
    assert actual==expected
    return actual,ast.parse((source/READER).read_bytes())

def verify():
    if not __debug__:raise RuntimeError('assertions required')
    (old,a),(new,b)=[tree(n) for n in PINS]
    assert len(old)==348 and len(new)==349 and set(new)-set(old)=={TEST}
    assert {k for k,v in old.items() if new.get(k)!=v}=={READER}
    assert not set(old)-set(new)
    leg=lambda module:next(f for f in module.body if isinstance(f,ast.AsyncFunctionDef) and f.name=='_leg')
    first,second=leg(a),leg(b)
    assert ast.unparse(second.body[2].test)=='wait > 0'
    assert ast.unparse(second.body[2].body[0])=='await asyncio.sleep(wait)'
    assert len(second.body[2].body)==2
    waits=second.body[2].body[1]
    assert ast.unparse(waits.test)=='reference_guard is not None'
    assert ast.unparse(waits.body[2].test)=='remaining > 0'
    assert ast.unparse(waits.body[2].body[3].test)=='first < second < pace.due'
    branch=second.body[7]
    assert ast.unparse(branch.test)=='preview_point' and isinstance(branch.body[-1],ast.Return)
    after=branch.body[2]
    assert ast.unparse(after.test)=='reference_guard is not None'
    assert [ast.unparse(x.test) for x in after.body[4:7]]==[
        'sent >= deadline',"sent < _COOL.get(client, {}).get('api.jup.ag', 0)",'sent < pace.due']
    assert ast.unparse(after.body[5].body[0])=="raise Unavailable('on cooldown')"
    assert sum(isinstance(n,ast.Await) and ast.unparse(n.value.func)=='asyncio.sleep' for n in ast.walk(second))==3
    # Revert just the guarded residual wait and the dispatch cooldown in a disposable syntax tree.
    # Every other executable statement, including the entire ordinary Order path, must then match.
    second.body[2].body[1]=first.body[2].body[1]
    after.body.pop(5)
    assert ast.dump(a)==ast.dump(b)
    return dict(manifests=PINS,old=len(old),new=len(new),unchanged=347,added=[TEST],changed=[READER],
                removed=[],elsewhere_identical=True,wait_sites=3)

if __name__=='__main__':print(verify())
