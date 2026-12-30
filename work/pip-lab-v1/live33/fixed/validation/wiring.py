"""Exercise the proposed ballot, row, signal payload and monitor in memory only."""
import ast
from collections import Counter
from dataclasses import asdict, dataclass, replace
import hashlib
import json
from pathlib import Path
import runpy
from types import SimpleNamespace as Box

HERE = Path(__file__).resolve().parent
I = runpy.run_path(str(HERE/'integration.py'))
P, R, require = I['P'], I['R'], I['require']
PIPE = HERE.parent/'routing/proposal/core/pipeline.py'


@dataclass(frozen=True)
class Ballot:
    approved: bool
    yes: int
    votes: tuple
    vetoes: tuple
    faults: tuple


def selected_nodes():
    tree = ast.parse(PIPE.read_bytes())
    process, = [x for x in ast.walk(tree) if isinstance(x, ast.AsyncFunctionDef) and x.name == 'process']
    ballot, = [x for x in process.body if isinstance(x, ast.AsyncFunctionDef) and x.name == 'ballot']
    skipped, = [x for x in tree.body if isinstance(x, ast.FunctionDef) and x.name == 'skipped']
    loop, = [x for x in process.body if isinstance(x, ast.For) and ast.unparse(x.iter)=='enumerate(ballots)']
    # Only the final review and candidate record construction. All file operations are excluded.
    def assignment(node,key):
        return isinstance(node,ast.Assign) and ast.unparse(node.targets[0]) == key
    start, = [i for i,node in enumerate(loop.body) if assignment(node,'at')]
    end, = [i for i,node in enumerate(loop.body) if assignment(node,'record')]
    body = [node for node in loop.body[start:end+1] if not any(
        isinstance(x,(ast.Import,ast.ImportFrom)) for x in ast.walk(node))]
    payload, = [node.args[1] for node in ast.walk(process)
                if isinstance(node,ast.Call) and ast.unparse(node.func)=='write'
                and 'signals.json' in ast.unparse(node.args[0])]
    monitor, = [node for node in process.body if isinstance(node,ast.If)
                and any(assignment(n,'self.status[\'quote_monitor\']') for n in node.body)]
    scope = ast.parse('async def run():\n    pass')
    template = scope.body[0]
    template.body = [ballot,*ast.parse('''token,decision,plan = await ballot(index, tokens[index])
ballot_book = book
faults = 0''').body,*body,
        ast.Assign(targets=[ast.Name(id='signal',ctx=ast.Store())],value=payload),
        monitor,*ast.parse('return decision, record, signal, self.status').body]
    program = ast.fix_missing_locations(ast.Module(body=[skipped, template],type_ignores=[]))
    require(not any(isinstance(node,(ast.Import,ast.ImportFrom)) for node in ast.walk(program)),
            'no imports allowed')
    forbidden = {'write','append','read','open','publish','remember','configure','input'}
    require(not any(isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and
                    node.func.id in forbidden for node in ast.walk(program)), 'no external operations')
    return compile(program,'<proposed review and outgoing in-memory payload only>','exec')


def complete(task):
    try:
        task.send(None)
    except StopIteration as done:
        return done.value
    finally:
        task.close()
    raise AssertionError('unexpected suspension')


def run_case(program, e, plan, token, *, fixed=True, voted=False, veto=False,
             fault=False, drift=False, mismatch=False, disarmed=True, raw=False):
    token = replace(token,x_status='synthetic')
    selection = I['Selection'](e,token,plan)
    selection.now = (1003.,14_000_000_000)
    selection.active = disarmed
    if drift:
        selection.input = I['snapshot'](token,I['Decimal']('1.0000000000000002'))
    if mismatch:
        token = replace(token,tokens_quote_raw=token.tokens_quote_raw+1)
    guard = selection.guard if fixed else None
    counters = Counter()
    yes = 12 if voted else 4
    voters = tuple(dict(agent=f'role{i}',vote='YES' if i < yes else 'NO') for i in range(12))
    initial = Ballot(voted,yes,voters,('MACRO_CHIEF',) if veto else (),
                     ('role0: test',) if fault else ())

    async def evaluate(*args,**kwargs):
        counters['evaluate'] += 1
        return initial,plan

    async def review(client,c,decision,directory):
        counters['external_stub'] += 1
        return decision

    def fingerprint(source):
        payload = json.dumps(source,sort_keys=True,allow_nan=False,separators=(',',':'))
        return hashlib.sha256(payload.encode()).hexdigest()

    M = P['M']
    status = M['status']([],at=1003.25)
    obj = Box(engine=Box(evaluate=evaluate),cycle=8,mode='live',watching=True,totals=Counter(),
              run_id='synthetic',dir=None,workers=None,status=status)
    status['agents'] = {k:Counter() for k in M['ROLES']}
    env = dict(self=obj,Decision=Ballot,reference_checks=[guard],tokens=[token],index=0,
               asdict=asdict,replace=replace,market=False,book=selection.book,current=selection.book,
               preview=False,clock=lambda:1003.,time=Box(monotonic_ns=lambda:14_000_000_000),
               client=object(),stopped=lambda:False,review=review,APPROVALS=10,
               ROLE_NAMES={},NAMES={},REQUIRED=set(),AGENTS=M['ROLES'],LABELS={},roster='original',
               growth_labels=[''],tg_guest=Box(sample_source=lambda _:None),
               trigger=lambda _:'fixture',scans=[],pair_times=[],fingerprint=fingerprint,
               recheck=R['recheck'],clear_quote=e['clear_quote'],quote_problem=e['quote_problem'],
               describe=e['describe'],summarize_quotes=e['summarize_quotes'])
    exec(program,env)
    decision,record,signal,out = complete(env['run']())
    require(decision == replace(initial, approved=False if fixed else voted),'decision change')
    require(counters['evaluate']==1 and counters['external_stub']==int(voted and not fixed),
            'extra review')
    require(obj.totals['approved']==int(voted and not fixed) and not obj.totals['entries'],
            'reference approval or entry')
    pair, = signal['candidates']
    row, = out['scans']
    require(signal['cycle']==row['cycle']==out['cycle'] and signal['run_id']==out['run_id'],
            'publication identity')
    require(pair==record['evidence'] and row['evidence_hash']==fingerprint(pair),'signal mismatch')
    require(row['approved'] == decision.approved and row['entered'] is False
            and row['votes']==initial.votes and row['vetoes']==initial.vetoes
            and row['faults']==initial.faults,'ballot changed')
    require(row['at']==1003. and row['amount']==plan.amount,'clock or size')
    require(not set(('quote_at','exit_quote_at')) & record.keys(), 'published leg in record header')
    ok = not fixed or not (drift or mismatch or not disarmed)
    if fixed and not ok:
        require(I['erased'](env['tokens'][0]), 'retained evidence')
    require(row['quote_coverage'] is ok and all(row.get(k)==pair[k] for k in ('quote_at','exit_quote_at')),
            'leg mismatch')
    m = out['quote_monitor']
    require(m['complete']==int(ok) and m['failed']==int(not ok)
            and m['fresh_until']==(1060 if ok else 0),'wrong public counts')
    if raw:
        return record,signal,out
    return [decision.approved,counters['external_stub'],m['complete'],m['failed'],m['fresh_until']]


def verify():
    e,_,token,plan = I['example']()
    program = selected_nodes()
    choices = {
        'original_reject':{},'reject_rate_drift':dict(drift=True),
        'forced_approval':dict(voted=True),'forced_approval_and_drift':dict(voted=True,drift=True),
        'veto_and_drift':dict(veto=True,drift=True),'fault':dict(fault=True,drift=True),
        'disarm_lost':dict(disarmed=False),'quantity_mutated':dict(mismatch=True),
        'ordinary_approval_stub':dict(fixed=False,voted=True),
        'ordinary_rejection':dict(fixed=False),
    }
    return {k:run_case(program,e,plan,token,**opts) for k,opts in choices.items()}
