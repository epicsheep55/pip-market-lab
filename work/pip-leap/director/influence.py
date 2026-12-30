"""Enumerate observable logical sensitivity of the existing ballot contract.

Only literal constants and three isolated pure counting predicates are extracted.
No voter, market activity, app initialization, external records or installation calls.
"""
from __future__ import annotations
from collections import Counter,namedtuple
from itertools import product
from pathlib import Path
from hashlib import sha256
import ast,json

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parents[1]/"pip-resilience"
PAIR=("WHALE_TRACKER","VOLUME_ANALYST")
FIXTURE=HERE.parent/"engineering/lineage/synthetic.json"
class Decision(namedtuple("Decision","votes yes vetoes approved faults")):
    pass

def extract():
    hashes={}
    constants={}
    methods=[]
    for filename,keys,names in (
        ("core/models.py",("ROLE_NAMES","VETOES","APPROVALS"),()),
        ("agents/strength.py",("REQUIRED","NAMES"),("qualified",)),
        ("core/voting_engine.py",(),("valid","tally"))):
        content=(SOURCE/filename).read_text(encoding="utf-8-sig")
        hashes[filename]=sha256(content.encode()).hexdigest()
        module=ast.parse(content)
        for node in module.body:
            if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
                key=node.targets[0].id
                if key in keys:
                    rhs=node.value
                    if key in ("REQUIRED","VETOES"):
                        assert isinstance(rhs,ast.Call) and isinstance(rhs.func,ast.Name) and rhs.func.id=="frozenset"
                        constants[key]=frozenset(ast.literal_eval(rhs.args[0]))
                    else:
                        constants[key]=ast.literal_eval(rhs)
            if isinstance(node,ast.FunctionDef) and node.name in names:
                assert not node.decorator_list
                for c in ast.walk(node):
                    if isinstance(c,ast.Call):
                        assert (isinstance(c.func,ast.Name) and c.func.id in
                            {"dict","list","set","type","len","bool","tuple","isinstance","sum","missing","Decision","valid"}
                            or isinstance(c.func,ast.Attribute) and c.func.attr in {"append","get","strip"})
                methods.append(node)
    assert sorted(n.name for n in methods)==["qualified","tally","valid"]
    def missing(*_):raise AssertionError("A complete synthetic ballot cannot require a replacement")
    env={"AGENTS":tuple(constants["ROLE_NAMES"]),"Decision":Decision,"missing":missing,**constants}
    exec(compile(ast.Module(body=methods,type_ignores=[]),"<isolated-ballot-predicates>","exec"),env)
    return env,hashes

def audit():
    env,hashes=extract()
    names=env["AGENTS"]
    risk=env["VETOES"]
    required=env["REQUIRED"]
    flexible=set(names)-required
    assert len(names)==12 and len(risk)==2 and len(required)==8 and risk<required
    assert flexible==set(PAIR)|{"X_SENTIMENT","TG_SCANNER"}
    assert env["APPROVALS"]==10
    labels=env["ROLE_NAMES"]|env["NAMES"]
    def ballot(support):
        rows=[dict(agent=k,vote="YES" if k in support else "NO",confidence=50,reason="complete synthetic ballot") for k in names]
        d=env["tally"](rows)
        ok=env["qualified"](d)
        assert not d.faults and d.yes==len(support)
        assert d.approved==(len(support)>=10 and risk<=support)
        assert ok==(len(support)>=10 and required<=support)
        return d.approved,ok
    hist=Counter()
    sets=[]
    for mask in product((False,True),repeat=12):
        support={k for k,on in zip(names,mask) if on}
        generic,strong=ballot(support)
        if generic:hist["generic_pass"]+=1
        if strong:
            hist["strength_ballot_pass"]+=1
            sets.append(support)
        hist["complete_masks"]+=1
    assert dict(hist)=={"complete_masks":4096,"generic_pass":56,"strength_ballot_pass":11}
    examples=json.loads(FIXTURE.read_text(encoding="utf8"))["scenario_summary"]
    both=[s for s in sets if set(PAIR)<=s]
    assert len(both)==4
    counter={}
    for example in ("ten_signers","nine_signers","nine_small_merge","one_under_floor","dex_below_1_5x"):
        replacement={k for k,side in zip(PAIR,examples[example]["votes"]) if side=="YES"}
        result=[]
        for support in both:
            others=support-set(PAIR)
            changed=others|replacement
            passed=ballot(changed)[1]
            result.append({"starting_yes":len(support),"other_yes":[labels[k] for k in sorted(others&flexible)],
                           "after_yes":len(changed),"meets_ballot_conditions":passed})
        counter[example]={"input":examples[example]["votes"],"cases":result}
    assert sum(x["meets_ballot_conditions"] for x in counter["nine_signers"]["cases"])==1
    assert sum(x["meets_ballot_conditions"] for x in counter["one_under_floor"]["cases"])==3
    tranches={}
    for n in (10,11,12):
        layer=[s for s in sets if len(s)==n]
        tranches[n]={
           "all":len(layer),
           "both_affirmative":sum(set(PAIR)<=s for s in layer),
           "pair_removal_fails_among_both":sum(not ballot(s-set(PAIR))[1] for s in layer if set(PAIR)<=s),
           "one_required_removal_fails":all(not ballot(s-{k})[1] for s in layer for k in required)}
    return {"scope":"Logical patterns only. Counts are not probabilities, observed frequencies or complete entry approvals.",
            "script_inputs_sha256":hashes,"fixture_sha256":sha256(FIXTURE.read_bytes()).hexdigest(),
            "counts":dict(hist),"required":[labels[k] for k in sorted(required)],
            "optional":[labels[k] for k in sorted(flexible)],"counts_by_number_yes":tranches,"pair_examples":counter}
if __name__=="__main__":
    result=audit()
    print(result["counts"],result["counts_by_number_yes"])
    (HERE/"influence.json").write_text(json.dumps(result,indent=2)+"\n",encoding="utf-8")
