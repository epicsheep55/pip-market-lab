"""Inspect the original static candidate and synthetic test syntax only."""
import ast,hashlib,sys
from pathlib import Path
assert sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
root=Path(__file__).resolve().parents[4]/"steps/screen/candidate"
def syntax(name,expected):
    raw=(root/name).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==expected, name
    return ast.parse(raw)

entry=syntax("data/entry_quotes.py","f1bdb81862225efe89a50f3e8d7acf801eb47e5602f3ec109d6ef34c729b6035")
tests=syntax("tests/test_entry_quotes.py","82f5fd4cd923f68ffbc5cf4470160d969f0c10e4d4c651d6a9a66b7bb979b4a6")
routes=syntax("tests/test_routes.py","a09108d4c0774861fefa989e05431b99e41ef46ad4cd9a6773ac3f99cdd3197f")
helper=next(n for n in tests.body if getattr(n,"name",None)=="_single_bridge")
calls=[n for n in ast.walk(helper) if isinstance(n,ast.Call) and ast.unparse(n.func)=="_step"]
assert len(calls)==2 and all([ast.unparse(t) for t in step.args[4:]]==["BRIDGE_A","venue"] for step in calls)
check=next(n for n in entry.body if getattr(n,"name",None)=="_screen_metadata")
assert "known.setdefault(address, label) != label" in ast.unparse(check)
assert "labels.update(known)" in ast.unparse(check)
tests_by_line={n.lineno:n for n in ast.walk(tests) if isinstance(n,ast.AsyncFunctionDef)}
for line in (183,211,305):
    f=tests_by_line[line]
    txt=ast.unparse(f)
    assert all(item in txt for item in ("'Raydium CP'","'Raydium'","result.quote_full"))
    print(f.name)
tags=next(ast.literal_eval(n.value) for n in ast.walk(routes) if isinstance(n,ast.Assign) and n.lineno==100)
assert (tags[105],tags[26],tags[46])==("Raydium","Raydium CLMM","Raydium CP")
# Independent invariant only. No imports or execution of source or fixture code.
def consistent(rows):
    return len({key for key,label in rows})==len(set(rows))
for buy,sale in ((105,46),(46,105),(105,26)):
    assert not consistent([("A",tags[buy]),("A",tags[sale])])
    assert consistent([("A",tags[buy]),("B",tags[sale])])
    assert consistent([("A",tags[buy]),("A",tags[buy])])
print("Static checks and nine invariant controls passed. No application tests executed.")
