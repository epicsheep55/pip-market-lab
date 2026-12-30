"""Only the selected validation statements are compiled in memory. No module import of a reader."""
import ast
import builtins
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
import math
from pathlib import Path
import re
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parent
PIN="f10f79abe6dd4d560cb62df0e69b803f7cd4df406f3c5eaf7ebd0f006a9b5f03"
SERVER="alpaca-trading-paper"
NAMES="get_market_movers get_news get_stock_snapshot get_stock_latest_quote get_stock_latest_trade get_stock_latest_bar get_stock_quotes get_stock_trades get_stock_bars get_most_active_stocks get_corporate_actions get_calendar get_clock".split()
ALLOWED=set(NAMES)


def require(ok):
    if not ok: raise ValueError("unexpected source or inert test boundary")


def snippets(tree,selected):
    fns={f.name:f for f in tree.body if type(f) is ast.FunctionDef}
    flags={n.targets[0].id:n.value for n in tree.body if type(n) is ast.Assign and
           len(n.targets)==1 and type(n.targets[0]) is ast.Name}
    require(ast.literal_eval(flags["NAME"])==SERVER)
    names=ast.literal_eval(flags["ALLOWED"].args[0])
    require(set(names)==ALLOWED and len(names)==len(ALLOWED))
    # Discard executable discovery, launch and file operations. Start from an invented response.
    loop=deepcopy(next(s for s in fns["check_config"].body if isinstance(s,ast.For)))
    run=loop.body[0]
    require(isinstance(run,ast.Assign) and ast.unparse(run.targets[0])=="out" and
            ast.unparse(run.value.func)=="sp.run" and ast.unparse(loop.target)=="name")
    run.value=ast.parse("records[name]",mode="eval").body
    config=ast.parse("def check_config(records):\n pass").body[0]
    config.body=[loop,ast.Return(ast.Constant(True))]
    # Select only the field filtering after a completed mock mover read.
    check=next(x for x in ast.walk(fns["capture"]) if isinstance(x,ast.If) and
          ast.unparse(x.test)=="mode == 'check'" and len(x.body)>=2)
    require(ast.unparse(check.body[0].targets[0])=="m" and ast.unparse(check.body[0].value.func)=="read")
    mover=ast.parse("def movers(m):\n result={}\n return result").body[0]
    mover.body[1:1]=deepcopy(check.body[1:])
    nodes=[config,mover]+[deepcopy(fns[s]) for s in sorted(selected)]
    for f in nodes:
        require(not f.decorator_list)
        f.body=[s for s in f.body if not (type(s) is ast.Import and ast.unparse(s)=="import math")]
    return nodes


def build(nodes):
    safe=set("type isinstance str int float bytes bool list dict set tuple len all any sorted abs RuntimeError ValueError KeyError TypeError Exception".split())
    env={"__builtins__":{k:getattr(builtins,k) for k in safe},"NAME":SERVER,"ALLOWED":ALLOWED,
         "re":re,"math":math,"Decimal":Decimal,"json":SimpleNamespace(loads=json.loads,dumps=json.dumps),
         "time":SimpleNamespace(time_ns=lambda:0),"tag":lambda unused:"FIXED"}
    module=ast.fix_missing_locations(ast.Module(nodes,[]))
    for n in ast.walk(module):
        require(not isinstance(n,(ast.Import,ast.ImportFrom,ast.Global,ast.Nonlocal,ast.ClassDef,
                          ast.With,ast.AsyncWith,ast.AsyncFunctionDef)))
        if isinstance(n,ast.Attribute):
            require(not n.attr.startswith("__") and n.attr not in ("open","run","read_bytes","read_text","write","connect"))
        if isinstance(n,ast.Name):
            require(n.id not in ("sp","shutil","Path","open","eval","exec","runpy","sys","os","__import__","connect",
                                 "start","capture","main","globals","locals","getattr","setattr"))
    exec(compile(module,"<pinned validation statements, invented inputs>","exec"),env)
    return env


BASE=set("public_error unique_pairs bad_constant sane_number decode inventory market read must valid_text safeval quote_fields news_fields".split())


def original():
    file=ROOT/"Original.txt"
    require(file.resolve()==file)
    raw=file.read_bytes()
    require(sha256(raw).hexdigest()==PIN)
    return build(snippets(ast.parse(raw),BASE))
