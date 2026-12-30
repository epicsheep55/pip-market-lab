"""Post-replay adversarial checks of two sealed reconciliation functions on fixtures only."""
import ast
from copy import deepcopy
from collections import Counter
from pathlib import Path
import re
import sys
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parent))
import check as c
import logic as m
import synthetic


def functions(path,expected,keys,bindings):
    code=c.file(path)
    m.demand(m.digest(code)==expected,'source')
    syntax=ast.parse(code)
    selected=[node for node in syntax.body if isinstance(node,ast.FunctionDef) and node.name in keys]
    m.demand(len(selected)==len(keys),'functions')
    exec(compile(ast.Module(body=selected,type_ignores=[]),str(path),'exec'),bindings)
    return SimpleNamespace(**{key:bindings[key] for key in keys})


def test():
    pins=c.sources()
    reader=c.load_reader()
    day=functions(c.LAB/'day/collect.py','35a1e437362c799f98a8119c480caad9cc86834c2640a98d7c447272a57c1dc3',
                  {'check','fixed_only'},{'re':re})
    split_hash=c.read(c.STUDY/'Design.json',c.PIN)['design']['files']['split.py']
    candidate=functions(c.STUDY/'split.py',split_hash,{'count','reconcile'},
                        {'day':day,'check':day.check,'CAT':m.LABELS})
    samples=synthetic.fixtures(reader)
    public,groups,extras=m.aggregate(samples,Counter(),1)
    candidate.reconcile(public['all'],groups)
    empty={name:candidate.count(reader,[]) for name in m.LABELS}
    comparisons=0
    for i in range(5):
        control=reader.aggregate([],Counter(),*reader.INTERVALS[i])
        rebuilt,alternative,_=m.aggregate([],Counter(),i)
        m.equal(rebuilt,control)
        m.equal(alternative,empty)
        assert control['all']['best'] is None and max(q['best'] for q in empty.values())==0
        synthetic.rejected(lambda:candidate.reconcile(control['all'],empty))
        candidate.reconcile(dict(control['all'],best=0),empty)
        comparisons+=1
    # These summaries cannot authenticate quote binding without independently replaying it.
    changed=deepcopy(groups)
    changed['direct']['bound']-=1
    candidate.reconcile(public['all'],changed)
    synthetic.rejected(lambda:m.equal(groups,changed))
    m.equal(pins,c.sources())
    return dict(script=m.digest(c.file(Path(__file__))),operator=split_hash,
                synthetic=m.digest(c.file(c.HERE/'Synthetic.json')),empty_intervals=comparisons,
                empty_public_best=None,empty_group_best=0,empty_reconciliation='rejected',
                adjusted_synthetic_public_best_zero='accepted',altered_bound_parent_margins='accepted',
                altered_bound_independent_replay='rejected',scope='synthetic only, no change to any source')


if __name__=='__main__':
    c.initialize()
    print(c.store('Edges.json',test()))
