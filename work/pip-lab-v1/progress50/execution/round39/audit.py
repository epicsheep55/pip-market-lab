"""PIP-363 static source inventory and structural reduction, no app modules."""
import ast, copy, hashlib, json, sys
from pathlib import Path

HERE=Path(__file__).resolve().parent
COPY=HERE.parents[1]/"steps/screen"
ORDER="data/entry_quotes.py"
OLD="2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c"
NEW="f1bdb81862225efe89a50f3e8d7acf801eb47e5602f3ec109d6ef34c729b6035"


def inventory(path):
    tables={}
    for f in sorted(path.rglob("*")):
        if f.is_file() and (f.suffix in {".py",".md",".cmd",".css",".js",".html",".txt",".svg"}
                            or f.name==".gitignore"):
            assert f.resolve(strict=True)==f
            tables[f.relative_to(path).as_posix()]=hashlib.sha256(f.read_bytes()).hexdigest()
    return tables


def calls(n,name):
    return [c for c in ast.walk(n) if isinstance(c,ast.Call) and ast.unparse(c.func)==name]


def reduce_program(program):
    """Undo precisely the added guard sites. A byte-independent AST diff must disappear."""
    revised=copy.deepcopy(program)
    fn={n.name:n for n in revised.body if isinstance(n,(ast.AsyncFunctionDef,ast.FunctionDef))}
    meta=fn["_screen_metadata"]
    assert ast.unparse(meta.body[1])=="known = labels.copy()"
    assert ast.unparse(meta.body[-1])=="labels.update(known)"
    assert len(calls(meta,"labels.update"))==1 and len(calls(meta,"labels.copy"))==1
    revised.body.remove(meta)
    impact=fn["_impact"]
    early=impact.body[1]
    assert isinstance(early,ast.If)
    assert ast.unparse(early.test)=="'priceImpact' in data and data.get('priceImpactPct') is not None"
    assert not [n for n in ast.walk(early) if isinstance(n,(ast.Return,ast.Yield,ast.Await))]
    assert len(calls(early,"Unavailable"))==3
    impact.body.remove(early)
    leg=fn["_leg"]
    assert leg.args.kwonlyargs[-1].arg=="labels" and ast.unparse(leg.args.kw_defaults[-1])=="None"
    leg.args.kwonlyargs.pop()
    leg.args.kw_defaults.pop()
    block,=[n for n in leg.body if isinstance(n,ast.Try)]
    assert len(block.body)==1 and len(calls(block.body[0],"_route"))==1
    retry=block.handlers[0]
    assert ast.unparse(retry.type)=="_BridgeMismatch"
    assert ast.unparse(retry.body.pop(0))=="_screen_metadata(data, src, dst, raw, out, {})"
    assert ast.unparse(leg.body[-2])=="_screen_metadata(data, src, dst, raw, out, labels if labels is not None else {})"
    assert leg.body[-3] is block
    leg.body.pop(-2)
    caller=fn["enrich_quotes"]
    lock,=[n for n in ast.walk(caller) if isinstance(n,ast.AsyncWith)]
    bind,=[n for n in lock.body if isinstance(n,ast.AnnAssign) and ast.unparse(n.target)=="labels"]
    assert ast.unparse(bind.value)=="{}"
    assert len(calls(caller,"_leg"))==2 and len(calls(leg,"_leg"))==1
    assert all(bind.lineno<c.lineno for c in calls(caller,"_leg"))
    lock.body.remove(bind)
    for invocation in calls(caller,"_leg")+calls(leg,"_leg"):
        extra=invocation.keywords.pop()
        assert extra.arg=="labels" and ast.unparse(extra.value)=="labels"
    return revised


def run():
    old=inventory(COPY/"before")
    new=inventory(COPY/"revision")
    delta={name:[old.get(name),new.get(name)] for name in sorted(old.keys()|new.keys())
           if old.get(name)!=new.get(name)}
    assert old[ORDER]==OLD and new[ORDER]==NEW
    assert set(delta)=={ORDER,"tests/test_entry_quotes.py","tests/test_order_consistency.py"},delta.keys()
    before=ast.parse((COPY/"before"/ORDER).read_bytes())
    revision=ast.parse((COPY/"revision"/ORDER).read_bytes())
    assert ast.dump(before)==ast.dump(reduce_program(revision))
    return dict(text_files_before=len(old),text_files_revision=len(new),differences=delta,
                same_after_removing_insertions=True,
                excluded=["font binary","environment template"],imports_executed=0)


if __name__=="__main__":
    assert sys.version_info[:2]==(3,12) and __debug__ and sys.flags.isolated
    print(json.dumps(run(),indent=2,sort_keys=True))
