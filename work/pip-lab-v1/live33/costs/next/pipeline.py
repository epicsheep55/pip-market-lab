"""Reconcile one reviewed telemetry wrapper without executing app code."""
import ast
from difflib import SequenceMatcher
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from textwrap import dedent

HERE = Path(__file__).resolve().parent
policy = run_path(str(HERE/'policy.py'))
BEFORE = policy['BEFORE']
NAME = 'core/pipeline.py'


def digest(data):
    return sha256(data).hexdigest()


def additions(before,after):
    a,b = before.splitlines(True),after.splitlines(True)
    return [dict(start=i,stop=j,replacement=b''.join(b[k:l]).decode('utf8'))
            for kind,i,j,k,l in SequenceMatcher(None,a,b,autojunk=False).get_opcodes()
            if kind!='equal']


def replay(before,changes):
    rows = before.splitlines(True)
    cursor = len(rows)
    for op in reversed(changes):
        i,j = op['start'],op['stop']
        assert 0<=i<=j<=cursor
        rows[i:j] = [op['replacement'].encode('utf8')]
        cursor=i
    return b''.join(rows)


def _route(module):
    fn, = [n for n in ast.walk(module) if isinstance(n,ast.AsyncFunctionDef) and n.name=='_routes']
    return fn


def _body(s):
    return ast.parse(dedent(s)).body


def normalize(fn):
    """Only accept the reviewed delegation of the existing client/token/plan call."""
    location = fn.body[-2].orelse
    while len(location)==1 and isinstance(location[0],ast.If):
        location = location[0].orelse
    if not any(isinstance(n,ast.AsyncFunctionDef) for n in location):
        return
    permitted = _body('''
        reading = False
        async def check(**options):
            nonlocal reading
            reading = True
            return await enrich_quotes(client, token, plan, **options)
    ''')
    assert [ast.dump(n) for n in location[:2]]==[ast.dump(n) for n in permitted]
    del location[:2]
    err, = location[0].handlers
    statement, = err.body
    if not (isinstance(statement,ast.Assign) and isinstance(statement.value,ast.IfExp)
            and ast.dump(statement.value.test)==ast.dump(ast.Name(id='reading',ctx=ast.Load()))
            and isinstance(statement.value.orelse,ast.Constant)
            and statement.value.orelse.value=='Quote skipped · route preparation unavailable'):
        raise ValueError('Different fallback')
    statement.value = statement.value.body
    calls = [n for n in ast.walk(fn) if isinstance(n,ast.Call) and getattr(n.func,'id','')=='check']
    assert len(calls)==3
    for call in calls:
        assert not call.args
        call.func.id = 'enrich_quotes'
        call.args = [ast.Name(id=v,ctx=ast.Load()) for v in ('client','token','plan')]


def equivalent(before,after):
    """Recheck reachability and args of the three original quote calls and money uses."""
    base,test = [ast.parse(t.decode('utf-8-sig')) for t in (before,after)]
    normalize(_route(test))
    assert ast.dump(_route(base))==ast.dump(_route(test))
    def monetary_nodes(module):
        calls = {'make_plan','cost_preview','quote_problem','route_risk','enrich_quotes','describe'}
        fields = {'amount','gas_usd','fee_pct','slippage_pct','max_entry','min_entry'}
        return sorted(ast.dump(n) for n in ast.walk(module)
            if (isinstance(n,ast.Call) and getattr(n.func,'id','') in calls)
            or (isinstance(n,ast.Attribute) and n.attr in fields))
    assert monetary_nodes(base)==monetary_nodes(test)
    return True


def monitor_fields(source):
    """Extract literal keys read by the telemetry function. No network or caller."""
    node, = (n for n in ast.parse(source).body if getattr(n,'name','')=='summarize_quotes')
    fields = set()
    for n in ast.walk(node):
        if isinstance(n,ast.Call) and getattr(n.func,'attr','')=='get':
            if isinstance(n.args[0],ast.Constant):
                fields.add(n.args[0].value)
        if isinstance(n,ast.Subscript) and isinstance(n.slice,ast.Constant):
            assert isinstance(n.ctx,ast.Load)
            fields.add(n.slice.value)
    # A generator expression also names cycle/at/scans, no price amounts.
    literals = {n.value for n in ast.walk(node) if isinstance(n,ast.Constant) and type(n.value) is str}
    fields.update(literals & {'cycle','at','scans'})
    assert not literals & {'entry_quote_raw','tokens_quote_raw','return_quote_raw','amount',
                           'gas_usd','fee_pct','fees','net','quoted_return_usdc','cost','quote_check'}
    return sorted(fields)


def snapshot(stage):
    rows = policy['report'](stage)
    before = (BEFORE/NAME).read_bytes()
    after = (stage/NAME).read_bytes()
    monitor = (stage/'core/quote_monitor.py').read_bytes()
    delta = additions(before,after)
    assert rows[NAME]['checked']==digest(after) and replay(before,delta)==after
    assert equivalent(before,after)
    assert all(v['same_terms'] for n,v in rows.items() if n not in (NAME,'data/market_checks.py'))
    return dict(files=rows,pipeline_delta=delta,monitor_sha256=digest(monitor),
                monitor_fields=monitor_fields(monitor.decode('utf-8-sig')))
