"""Read frozen source as syntax only. Count disjoint role groups by combinations."""
import ast
from hashlib import sha256
from math import comb
from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[3] / "steps/screen/strict"
PINS = {
    "agents/registry.py":"a5b8273ffcaf78b432b5ae35d4a5339fe384fa2002354c7e9dfc032355f54b59",
    "agents/strength.py":"47e51f3f76c1b10b28ac01be78a84bf2c99ee498df4fb03c94319d52c2a43036",
    "agents/market.py":"96f07dc35d0ac97749c7a732a4010063c40a6f955b38be7c7cbc7ff9d33c87a3",
    "core/models.py":"b1bc5172e354d3339c1969e4a73068c9b2937e055815557e25b8a9140353c66a",
    "core/voting_engine.py":"73ef1fc0ed406bc431dd96e211108bf8aa43f1e5782c311b58c007c7897e6470",
}


def read(file):
    body=(ROOT/file).read_bytes()
    assert sha256(body).hexdigest()==PINS[file]
    return ast.parse(body)


def bindings(tree):
    return {n.targets[0].id:n.value for n in tree.body if isinstance(n,ast.Assign)}


def same(node,expr):
    assert ast.dump(node)==ast.dump(ast.parse(expr,mode="eval").body)


def check():
    registry,policy,market,models,engine=map(read,PINS)
    declared,=[n.value for n in registry.body if isinstance(n,ast.AnnAssign) and n.target.id=="VOTERS"]
    roles={ast.literal_eval(k):v.id for k,v in zip(declared.keys,declared.values,strict=True)}
    settings=bindings(models)
    original=ast.literal_eval(settings["ROLE_NAMES"])
    same(settings["AGENTS"],"tuple(ROLE_NAMES)")
    count=len(roles)
    assert len(declared.keys)==count==len(set(roles.values()))==12 and tuple(roles)==tuple(original)
    assert "SCOUT" not in roles
    quorum=ast.literal_eval(settings["APPROVALS"])
    strength=bindings(policy)
    renamed=ast.literal_eval(strength["NAMES"])
    assert strength["REQUIRED"].func.id==settings["VETOES"].func.id=="frozenset"
    required=ast.literal_eval(strength["REQUIRED"].args[0])
    veto=ast.literal_eval(settings["VETOES"].args[0])
    assert quorum==10 and veto=={"RUG_GUARD","MACRO_CHIEF"} and veto<required<set(roles)
    assert len(required)==8 and len(renamed)==3 and set(renamed)&required=={"DEV_WATCHER"}
    # The market mode calls different functions through three existing slots.
    market_fn={n.name:n for n in market.body if isinstance(n,ast.AsyncFunctionDef)}
    policy_fn={n.name:n for n in policy.body if isinstance(n,ast.FunctionDef)}
    for key in renamed:
        branch=market_fn[roles[key]].body[0]
        same(branch.test,"getattr(ctx,'market',None) is not None")
        imp,ret=branch.body
        assert imp.module=="agents.strength" and ret.value.func.id==imp.names[0].name
        assert policy_fn[ret.value.func.id].body[0].value.value==key
    # Confirm the independent model counts the same literal gates. No app execution.
    tally,=[n for n in engine.body if getattr(n,"name",None)=="tally"]
    same(tally.body[-1].value.args[3],"yes>=APPROVALS and not vetoes and not errors")
    same(tally.body[-2].value,"tuple(a for a in AGENTS if a in VETOES and seen[a]['vote']!='YES')")
    same(tally.body[-3].value,"sum(v['vote']=='YES' for v in ordered)")
    same(policy_fn["qualified"].body[-1].value,
         "decision.approved and not decision.faults and not decision.vetoes and "
         "REQUIRED <= {v['agent'] for v in decision.votes if v['vote']=='YES'}")
    extra,=[node for node in ast.walk(engine) if isinstance(node,ast.If)
            and ast.unparse(node.test)=="market is not None"]
    same(extra.body[0].value,
         "qualified(d) and usable(ctx) and market.flagged is False and not warning(token) and not ctx.reference_only")
    same(extra.body[1].value,"replace(d,approved=ok)")

    # Closed form inclusion counts, independent of evaluating any ballots.
    matrix=[]
    for yes in range(quorum-1,count+1):
        total=comb(count,yes)
        both=comb(count-len(veto),yes-len(veto))
        all_required=comb(count-len(required),yes-len(required))
        matrix.append(dict(yes=yes,allocations=total,missing_veto=total-both,
                           both_vetoes_but_missing_required=both-all_required,
                           all_required_below_quorum=all_required if yes<quorum else 0,
                           all_required_and_quorum=all_required if yes>=quorum else 0))
    assert [tuple(row.values()) for row in matrix]==[
        (9,220,100,116,4,0),(10,66,21,39,0,6),(11,12,2,6,0,4),(12,1,0,0,0,1)]
    at_quorum=sum(row["allocations"] for row in matrix if row["yes"]>=quorum)
    both_clear=at_quorum-sum(row["missing_veto"] for row in matrix if row["yes"]>=quorum)
    all_clear=sum(row["all_required_and_quorum"] for row in matrix)
    assert (at_quorum,both_clear,all_clear)==(79,56,11)
    assert "MIGRATION" in required-veto and "X_SENTIMENT" not in required
    assert "TG_SCANNER" not in required
    return dict(sources=len(PINS),registered=count,quorum=quorum,required=len(required),
                veto_roles=sorted(original[k] for k in veto),
                mode_changes=[dict(original=original[k],market=v,required=k in required)
                              for k,v in renamed.items()],
                matrix=matrix,quorum_allocations=at_quorum,also_clear_vetoes=both_clear,also_clear_required=all_clear,
                example="With ten yes votes, no votes from Price strength and Migration clear both vetoes but fail the required roles. No votes from Price strength and Pool stability clear the role conditions.",
                caveat="Distinct complete fault-free vote patterns only. Market history, warnings, flags and reference mode can still block a pair. These counts are not odds.",
                observed_votes=0,verified_trades=0,live_authority=False)


if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
