"""Research-only evidence arithmetic. Pure functions on invented integer quantities."""

from dataclasses import dataclass

MAXIMUM=2**64-1

@dataclass(frozen=True)
class Evidence:
    snapshot:int
    allowance:int
    planned_fee:int
    ending:int
    reported_fee:int
    before:tuple[int,...]
    after:tuple[int,...]
    expected_count:int
    same_subject_and_units:bool=True
    same_simulation:bool=True
    time_order:str='unknown'

def quantity(n):
    return type(n) is int and 0<=n<=MAXIMUM

def decide(x):
    """Split the endpoint observation from the grade of the optional explanation."""
    core=(x.snapshot,x.allowance,x.planned_fee,x.ending)
    def unresolved(status,direction='unavailable'):
        return dict(evidence=status,comparison=direction,category=None,chronology=None)
    if not all(v is None or quantity(v) for v in core):return unresolved('inconsistent')
    if any(v is None for v in core):return unresolved('absent')
    planned=x.allowance+x.planned_fee
    if x.snapshot<planned:return unresolved('unsupported_model')
    expected=x.snapshot-planned
    relation='equal' if x.ending==expected else 'below' if x.ending<expected else 'above'
    details=(x.reported_fee,x.before,x.after,x.expected_count,x.same_subject_and_units,x.same_simulation)
    if (any(v is not None and v is not True for v in (x.same_subject_and_units,x.same_simulation)) or
        x.reported_fee is not None and (not quantity(x.reported_fee) or x.reported_fee!=x.planned_fee) or
        x.expected_count is not None and (type(x.expected_count) is not int or not 1<=x.expected_count<=256)):
        return unresolved('inconsistent',relation)
    for group in (x.before,x.after):
        if group is not None and (type(group) is not tuple or not 1<=len(group)<=256 or
            x.expected_count is not None and len(group)!=x.expected_count or not all(quantity(v) for v in group)):
            return unresolved('inconsistent',relation)
    if x.after is not None and x.after[0]!=x.ending:return unresolved('inconsistent',relation)
    if x.before is not None and x.after is not None and (
        len(x.before)!=len(x.after) or sum(x.before)!=sum(x.after)+x.planned_fee):
        return unresolved('inconsistent',relation)
    if any(v is None for v in details):return unresolved('absent',relation)
    if x.before[0]<planned:return unresolved('unsupported_model',relation)
    payer_start=x.before[0]
    actual_debit=payer_start-x.ending
    changed_start=payer_start!=x.snapshot
    changed_cost=actual_debit!=planned
    if changed_start and changed_cost:
        category='cancel' if relation=='equal' else 'both_visible'
    elif changed_start: category='start_only'
    elif changed_cost: category='debit_only'
    else: category='agreement'
    timing='same_balance_observed'
    if changed_start:
        timing={'earlier':'earlier_snapshot_differs','later':'simulation_older'}.get(x.time_order,'unknown_order')
    return dict(evidence='coherent',comparison=relation,category=category,chronology=timing)

