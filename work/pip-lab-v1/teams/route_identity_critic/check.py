"""Read staged Python as text only. No app imports, provider payloads or transactions."""
import ast
import hashlib
import json
from pathlib import Path
import sys

if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
        and sys.flags.no_site and sys.dont_write_bytecode):
    raise RuntimeError("Use CPython 3.12 -I -B -S")
HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1]
SOURCES = ('sol_notice/v5/scratch/live', 'pool_proof/review/scratch/live')
files = {}
hashes = {}
for name in ('routes.py', 'rpc.py', 'preflight.py', 'session.py'):
    left, right = [(LAB / folder / name).read_bytes() for folder in SOURCES]
    assert left == right
    hashes[name] = hashlib.sha256(left).hexdigest()
    files[name] = ast.parse(left)
tree = files['preflight.py']


def function(name):
    node, = (n for n in tree.body if getattr(n, 'name', None) == name)
    return node


def request(name):
    call, = (n for n in ast.walk(function('_prepare'))
             if isinstance(n, ast.Call) and ast.unparse(n.func) == 'rpc.call'
             and ast.literal_eval(n.args[0]) == name)
    fields = call.args[1].elts[1]
    return {ast.literal_eval(k): v for k, v in zip(fields.keys, fields.values, strict=True)}


def variable(name):
    node, = (n for n in function('_prepare').body if isinstance(n, ast.Assign)
             and ast.unparse(n.targets[0]) == name)
    return ast.unparse(node.value)


query = request('simulateTransaction')
assert 'innerInstructions' not in query
assert ast.literal_eval(query['commitment']) == 'confirmed'
assert ast.literal_eval(request('getMultipleAccounts')['commitment']) == 'finalized'
assert ast.unparse(query['accounts']) == "{'addresses': addresses, 'encoding': 'base64'}"
assert variable('mints') == '(src, dst, WSOL)'
assert variable('addresses') == '[owner, *(ata(owner, m, programs[m]) for m in mints)]'
assert variable('ancillary') == 'sorted(writable.difference(addresses))'
assert variable('keys') == '[*addresses, *route.lookups, *ancillary]'
assert 'return reply[\'result\']' in ast.unparse(files['rpc.py'])
assert 'response[\'value\']' in ast.unparse(function('_value'))
assert 'prior = rows[ancillary.index(str(tracker))]' in ast.unparse(function('_tracker_note'))
assert 'raise PreflightError(reason)' in ast.unparse(function('_prepare'))
assert '_PREPARATION_NOTICES.get(key,' in ast.unparse(files['session.py'])
prepared = [a.target.id for a in function('Prepared').body if isinstance(a, ast.AnnAssign)]
assert prepared == ['message', 'last_height', 'fee', 'rent', 'output', 'slot']

# Reject any unclassified use or escaping alias of the simulation object.
parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
reads = set()
for n in ast.walk(tree):
    if not (isinstance(n, ast.Name) and n.id == 'simulated' and isinstance(n.ctx, ast.Load)):
        continue
    use = parents[n]
    if isinstance(use, ast.Subscript) and use.value is n:
        reads.add(ast.literal_eval(use.slice))
    elif isinstance(use, ast.Attribute) and use.attr == 'get':
        call = parents[use]
        assert isinstance(call, ast.Call) and call.func is use
        reads.add(ast.literal_eval(call.args[0]))
    elif isinstance(use, ast.Compare) and use.comparators == [n]:
        assert isinstance(use.ops[0], ast.In)
        reads.add(ast.literal_eval(use.left))
    else:
        assert isinstance(use, ast.Call) and ast.unparse(use.func) in (
            'type', '_tracker_note', '_balance_reason')
assert reads == {'accounts', 'err', 'fee', 'loadedAddresses', 'postBalances',
                 'preBalances', 'replacementBlockhash', 'unitsConsumed'}

# Two equivalent account-role layouts, two distinct eight-byte native discriminators.
roles = json.loads((LAB / 'teams/first_route/Official.json').read_text())['instructions']
variants = {'buy_v2': 'b817ee6167c5d33d', 'buy_exact_quote_in_v2': 'c2ab1c46684d5b2f'}
assert len({json.dumps({k: v for k, v in roles[name].items() if k != 'rows'},
                       sort_keys=True) for name in variants}) == 1
for name, marker in variants.items():
    assert hashlib.sha256(('global:' + name).encode()).hexdigest()[:16] == marker

# Information-only witness. Symbols here are not serialized response bodies.
# Even if each ignored field pointed to a different marker, the projection agrees.
ignored = ('logs', 'returnData', 'innerInstructions')
projected = set()
for marker in variants.values():
    symbolic = {k: 'same' for k in reads}
    symbolic.update(dict.fromkeys(ignored, marker))
    projected.add(tuple(symbolic[k] for k in sorted(reads)))
assert len(projected) == 1
result = dict(staged_sources=SOURCES, identical_sha256=hashes, simulation_options=sorted(query),
              poststate_accounts=4, simulation_fields_consumed=sorted(reads),
              unused_trace_fields=ignored, prepared_fields=prepared,
              native_discriminators=variants, distinct_symbolic_projections=len(projected))
out = HERE / 'Evidence.json'
data = json.dumps(result, indent=2) + '\n'
if out.exists():
    assert out.read_text(encoding='utf-8') == data
else:
    out.write_text(data, encoding='utf-8')
print('Verified two staged copies, eight consumed simulation fields and two distinct markers.')
