"""Generate a minimal text diff in memory and isolate its exact decoder statements."""
import ast
from decimal import Decimal,localcontext
from difflib import unified_diff
from hashlib import sha256
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parents[1]/"steps/screen/refined/data/market_checks.py"
PIN="7401f263e840ba4aad1d2b838fe3a8237cbc68b2a763280ad8a30e8cf0131107"


def builds():
    content=SOURCE.read_bytes()
    if sha256(content).hexdigest()!=PIN:
        raise ValueError("public reader has changed")
    original=content.decode("utf-8").replace("\r\n","\n")
    helper=(HERE/"decoder.py").read_text("utf-8")
    tree=ast.parse(helper)
    both=[ast.get_source_segment(helper,n) for n in tree.body
          if type(n) is ast.FunctionDef and n.name in {"_decimal","_constant"}]
    assert len(both)==2
    insert="\n\n\n".join(both).replace("_decimal(","_order_decimal(").replace("_constant(","_order_constant(")
    old='''        data = json.loads(body, object_pairs_hook=_unique,
                          parse_float=Decimal if url == QUOTE else float)'''
    new='''        if url == QUOTE:
            with localcontext():
                data = json.loads(body, object_pairs_hook=_unique, parse_float=_order_decimal,
                                  parse_constant=_order_constant)
        else:
            data = json.loads(body, object_pairs_hook=_unique, parse_float=float)'''
    revised=original
    for old_text,new_text in [("from decimal import Decimal\n","from decimal import Decimal, localcontext\n"),
                              ("async def _request(",insert+"\n\n\nasync def _request("),(old,new)]:
        assert revised.count(old_text)==1
        revised=revised.replace(old_text,new_text)
    diff="".join(unified_diff(original.splitlines(True),revised.splitlines(True),
                              fromfile="a/data/market_checks.py",tofile="b/data/market_checks.py"))
    return original,revised,diff


def isolate(revised):
    tree=ast.parse(revised)
    helpers=[n for n in tree.body if isinstance(n,ast.FunctionDef)
             and n.name in {"_unique","_order_decimal","_order_constant"}]
    item,=[n for n in tree.body if type(n) is ast.AsyncFunctionDef and n.name=="_request"]
    limit,=[n for n in tree.body if isinstance(n,ast.Assign) and ast.unparse(n.targets[0])=="_LIMIT"]
    wrapper,=item.body
    size,=[n for n in ast.walk(wrapper) if isinstance(n,ast.If) and ast.unparse(n.test)=="len(body) > _LIMIT"]
    fn=ast.parse("def decode(body,url): pass").body[0]
    fn.body=[size]+wrapper.body[-3:]
    assert ast.unparse(fn.body[2].test)=="not isinstance(data, dict)"
    assert ast.unparse(fn.body[3])=="return data"
    nodes=ast.Module(body=[limit,*helpers,fn],type_ignores=[])
    allowed={"ValueError","len","dict","isinstance","Unavailable","Decimal","json.loads","localcontext","value.is_finite"}
    for n in ast.walk(nodes):
        if isinstance(n,ast.Call) and ast.unparse(n.func) not in allowed:
            raise ValueError("unexpected extracted dependency")
    env=dict(__builtins__={t.__name__:t for t in (dict,len,isinstance,ValueError,float)},
             Decimal=Decimal,localcontext=localcontext,json=json,QUOTE=True,Unavailable=ValueError)
    exec(compile(nodes,"<isolated response statements>","exec"),env)
    return env["decode"]
