"""Exact integer reference checks for the PIP-169 independent critic."""
from pathlib import Path
from hashlib import sha256
import sys
import json

HERE = Path(__file__).resolve().parent
LEAD = HERE.parent
LAB = LEAD.parent.parent
CONFIG = 'a1ed250bf9ae3ce270870e59d30ecaf287f8a3b28f6d36cca18d6c4c0858d0e0'
PLAN = 'fe619f3be8c9d62e619bc7b60f3e466b9614f83ea22d30d210609f5e02bb958b'
BUY = 620_000
CASES = {'standard': (20, 3_100), 'stress': (50, 6_200)}

def require(condition, name='check'):
    if not condition:
        raise ValueError(name)

def read(path, digest=None):
    require(path == path.resolve() and path.is_relative_to(LAB))
    data = path.read_bytes()
    if digest:
        require(sha256(data).hexdigest() == digest, path.name)
    return data

def publish(filename, obj):
    require(sys.version_info[:2] == (3,12) and sys.flags.isolated and
            sys.flags.no_site and sys.dont_write_bytecode)
    target = HERE / filename
    require(target == target.resolve() and target.parent == HERE)
    buf = (json.dumps(obj, sort_keys=True, allow_nan=False, indent=2)+'\n').encode()
    if not target.exists():
        with target.open('xb') as f:
            f.write(buf)
    require(read(target) == buf, 'Preserve earlier result')
    return sha256(buf).hexdigest()

def exact(entry, sale, bp, fixed):
    """Price inputs are integers with the same unit on both sides."""
    require(all(type(x) is int for x in (entry, sale, bp, fixed)))
    require(entry > 0 and sale >= 0 and 0 <= bp < 10000 and fixed >= 0)
    return BUY * sale * (10_000 - bp)**2 // (entry * 10_000**2) - BUY - 2 * fixed

def synthetic_costs():
    entry = 100_000_000
    examples = {}
    for case, (bp, fixed) in CASES.items():
        divisor = BUY * (10_000 - bp)**2
        targets = [(entry * 10_000**2 * (BUY + 2 * fixed + threshold) + divisor - 1) // divisor
                   for threshold in (0, 1)]
        rows = [(sell, exact(entry, sell, bp, fixed))
                for sell in (entry, targets[0]-1, targets[0], targets[1]-1, targets[1])]
        require(rows[0][1] == {'standard': -8_678, 'stress': -18_585}[case])
        require([a[1] for a in rows[1:]] == [-1, 0, 0, 1])
        examples[case] = dict(entry=entry,sale_net_pairs=rows,
                              smallest_eligible_balance=(BUY+2*fixed)*10)
    return examples

def decompose(cautious, comparator):
    """Each map records closed dollar changes by day and symbol, with unknowns retained."""
    keys = set(cautious) | set(comparator)
    common = set(cautious) & set(comparator)
    unknown = {key for key in keys if (key in cautious and cautious[key][1] is None)
               or (key in comparator and comparator[key][1] is None)}
    common -= unknown
    only_cautious = set(cautious)-set(comparator)-unknown
    only_other = set(comparator)-set(cautious)-unknown
    diff = lambda k: cautious.get(k,(None,0))[1]-comparator.get(k,(None,0))[1]
    overlap = sum(diff(k) for k in common)
    c_only = sum(diff(k) for k in only_cautious)
    o_only = sum(diff(k) for k in only_other)
    require(overlap+c_only+o_only == sum(diff(k) for k in keys-unknown))
    same = [k for k in common if cautious[k][0] == comparator[k][0]]
    require(all(diff(k) == 0 for k in same), 'same order must match')
    return dict(both_closed=len(common), same_symbol=len(same),
                better_on_shared=sum(diff(k)>0 for k in common),
                worse_on_shared=sum(diff(k)<0 for k in common),
                shared_net_difference=overlap,
                cautious_only=len(only_cautious), cautious_only_contribution=c_only,
                other_only=len(only_other), other_only_contribution=o_only,
                unknown_days=len(unknown), closed_subtotal_difference=overlap+c_only+o_only)
