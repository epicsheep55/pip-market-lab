"""Read-only consistency of a *closed* review. Never a price, approval or trade."""
import ast
from hashlib import sha256
import json
from pathlib import Path
import runpy
from typing import NamedTuple

P = Path(__file__).resolve().parent


def sealed(path, pin):
    source = path.read_bytes()
    if sha256(source).hexdigest() != pin:
        raise ValueError('different prior source')
    return source


def definitions():
    source = sealed(P.parents[1]/'live33/fixed/validation/sixty/adapter.py',
                    '55d61625b77771b67eb309311207d3ec64a98672645d647ef07590885e01b69e')
    # Reuse only three pure assertions/arithmetic helpers, never the transport.
    defs = [x for x in ast.parse(source).body if isinstance(x,ast.FunctionDef)
            and x.name in ('_need','_stamp','_span')]
    if len(defs)!=3:
        raise ValueError('time contract')
    names = {'N':10**9}
    exec(compile(ast.Module(body=defs,type_ignores=[]),'local time math','exec'), names)
    role = P.parent/'route_roles/roles.py'
    sealed(role, '8e3e26ff473e9b6b2650a1de805881841dbd1582c4ca37879d94e661dcca6682')
    return runpy.run_path(str(role)), names['_stamp'], names['_span']


ROLES, _stamp, _span = definitions()
previous = ROLES['assess']
N = 1_000_000_000


class Anchor(NamedTuple):
    # Independently supplied *before* comparison. A matching locally computed
    # fingerprint establishes equality, never the authenticity of the record.
    series: int
    scope: tuple
    attempt: int
    revision: int
    clock_id: int
    entry_id: int
    sale_id: int
    entry_route: int
    sale_route: int
    minimum: int
    origin: tuple
    ttl_ns: int
    review: tuple
    published: tuple
    total: int
    closed: bool
    freeze_digest: str | None = None
    resolution_ns: int | None = None


class Edge(NamedTuple):
    side: str
    series: int
    attempt: int
    revision: int
    clock_id: int
    request_id: int
    parent_id: int | None
    route: int
    leg: tuple


class Bundle(NamedTuple):
    snapshot: tuple
    anchor: Anchor | None
    trace: tuple | None


class _Block(Exception):
    pass


def valid(value, reason):
    if not value:
        raise _Block('held', reason)


def present(value, reason):
    if value is None:
        raise _Block('unknown', reason)


def atomic(x):
    return type(x) is int and 1 <= x < 2**64


def same(x,y):
    if type(x) is not type(y):
        return False
    if isinstance(x,tuple):
        return len(x)==len(y) and all(same(i,j) for i,j in zip(x,y))
    return (x is None or type(x) in (str,int,bool)) and x==y


def commitment(snapshot, trace, anchor):
    payload = (snapshot, trace, anchor._replace(freeze_digest=None))
    encoded = json.dumps(payload, allow_nan=False, ensure_ascii=True, separators=(',',':')).encode('ascii')
    return sha256(encoded).hexdigest()


def timing(snapshot, anchor):
    x = snapshot
    ordered = (x.screen, x.begin, x.entry.send, x.entry.done, x.sale.send,
               x.sale.done, x.review, x.published)
    if any(stamp is None for stamp in ordered) or anchor.origin is None:
        raise _Block('unknown','clock_missing')
    if anchor.resolution_ns is None or anchor.resolution_ns != 1:
        raise _Block('unknown','precision_unproven')
    valid(type(anchor.resolution_ns) is int,'invalid_precision')
    present(anchor.ttl_ns,'life_missing')
    valid(atomic(anchor.ttl_ns),'invalid_life')
    # At the common origin the required mint proof already exists. Its
    # entire lifetime is 30 s, so a longer *remaining* life is impossible.
    valid(anchor.ttl_ns <= 30*N, 'life_exceeds_mint_limit')
    valid(same(x.review,anchor.review) and same(x.published,anchor.published),'review_mismatch')
    try:
        points = [_stamp(v) for v in ordered]
        source = _stamp(anchor.origin)
        # Evidence may precede the screen. Both readings must precede entry.
        # The supplied TTL is the remaining common life at this one origin.
        elapsed = [_span(i,j) for i,j in zip(points,points[1:])]
        _span(source,points[2])
        # Insert the common lifetime anchor into both timelines. Sorting is
        # valid only if every adjacent pair agrees on order on both clocks.
        # Charge each known segment, including those before entry dispatch.
        prefix = sorted((source,*points[:3]))
        steps = [_span(i,j) for i,j in zip(prefix,prefix[1:])]
        def through_publication(start):
            return sum(steps[prefix.index(start):]) + sum(elapsed[2:])
        source_life = through_publication(source)
        cycle_life = through_publication(points[0])
        batch_life = through_publication(points[1])
    except (TypeError,ValueError):
        raise _Block('held','clock_invalid') from None
    valid(min(j-i for i,j in zip(points[2],points[4])) >= 2_125_000_000,'spacing')
    # Sum per-interval maxima. Neither clock can give back elapsed time.
    valid(sum(elapsed[2:5]) <= 12*N, 'pair_expired_by_sale')
    valid(sum(elapsed[2:]) <= 12*N, 'pair_expired_by_publication')
    valid(batch_life < 20*N and cycle_life < 30*N, 'batch_expired')
    valid(source_life <= anchor.ttl_ns,'source_expired')


def _match(b):
    x, a, trace = b
    present(a,'missing_anchor')
    valid(type(a) is Anchor, 'malformed_anchor')
    present(trace,'missing_history')
    valid(type(trace) is tuple,'mutable_history')
    present(a.closed,'completion_unknown')
    valid(a.closed is True and type(a.total) is int and a.total==2, 'unclosed_or_retried')
    if len(trace)<2 or x.entry is None or x.sale is None:
        raise _Block('unknown','missing_leg')
    valid(len(trace)==2,'retry_or_extra_event')
    valid(type(x.entry) is ROLES['Leg'] and type(x.sale) is ROLES['Leg'],'leg_type')
    for id_ in (a.series,a.attempt,a.revision,a.clock_id,a.entry_id,a.sale_id,
                a.entry_route,a.sale_route,a.minimum):
        present(id_,'identity_missing')
        valid(atomic(id_), 'identity_type')
    valid(a.attempt==1 and a.entry_id!=a.sale_id,'retry_or_reused_id')
    valid(ROLES['_scope'](a.scope) and same(a.scope,x.scope),'selection_mismatch')
    for edge,side,req,parent,route,leg in (
            (trace[0],'entry',a.entry_id,None,a.entry_route,x.entry),
            (trace[1],'sale',a.sale_id,a.entry_id,a.sale_route,x.sale)):
        valid(type(edge) is Edge,'trace_type')
        valid(same(edge.side,side) and same(edge.request_id,req)
              and same(edge.parent_id,parent),'wrong_parent_or_direction')
        valid(same(edge.series,a.series) and same(edge.attempt,a.attempt),'different_attempt')
        valid(same(edge.revision,a.revision) and same(edge.route,route),'different_route')
        valid(same(edge.clock_id,a.clock_id),'different_clock')
        valid(same(edge.leg,leg) and same(leg.scope,a.scope),'unbound_leg')
    valid(all(same(a.minimum,v) for v in (x.entry.minimum_raw,x.sale.request_raw,x.sale.input_raw)),
          'different_minimum')
    timing(x,a)
    present(a.freeze_digest,'no_independent_commitment')
    valid(same(a.freeze_digest,commitment(x,trace,a)), 'changed_closure')


def review(bundle):
    """A structural consistency finding only. A prior hold remains a hold."""
    old = 'unknown'
    try:
        valid(type(bundle) is Bundle and type(bundle.snapshot) is ROLES['Snapshot'], 'snapshot_type')
        old = previous(bundle.snapshot)['intersection']
        _match(bundle)
        state, reason = 'supported', 'consistent_at_recorded_review'
    except _Block as err:
        state, reason = err.args
    except (TypeError, AttributeError, ValueError, IndexError, OverflowError):
        state, reason = 'held', 'invalid_projection'
    result = ROLES['intersect'](old, state, 'supported', 'supported')
    return dict(prior=old,chain=state,intersection=result,reason=reason,
                research_only=True,approval=False,live_authority=False,verified_trades=0)
