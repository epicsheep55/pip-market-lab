"""Read-only audit for two named receipts. No controller or simulation is executed."""
import argparse
import ast
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE=Path(__file__).resolve().parent
STUDY=HERE.parents[1]
OP=STUDY/"operator"
PREVIOUS=HERE.parent/"parallel"
RELEASE="0140b5af9bc2f0611527ed9360982080717782df7bc0729ee2d90e39698a0951"
NINE={"stocks":"ideas","crypto":"robustness","property":"costs","combined":"challenge","spot":"execution",
      "capacity":"robustness/capacity","small":"challenge/fractional","bills":"costs/secondary",
      "depth":"execution/depth"}
TEN={**NINE,"usquote":"operator/paper"}
JOBS={"nine":NINE,"ten":TEN}
PATHS={"nine":("Nine.json","markets.py"),"ten":("Ten.json","ten.py")}
PINS={
 "Nine.json":"b896695b72ced5024b2d21d928d9795ea83da7e3ca3feea2942b3102eafa2130",
 "markets.py":"03ea9a095ef46290938f32d5da487b778637000320468568716ce50e2bc483f4",
 "ten.py":"83d6fc8b25c68d287b9184a4b433b59e087faa74901deb99da2cd87aa6aff82d",
 "paper/simulate.py":"f01b78a0d1fa965e3eabd36b0560866142823b743470eb1115d29ac36d1672ae",
 "paper/screen.py":"b36ec6a31b28def8c09ec34168e8113cb2cd723d9d816df28db1773d62b60508",
 "iex.py":"5b1a83c7ac9fa479721a15abebe23433fefb5cfaea9f162ae90bbcf9b05e99f6",
 "paper/Plan.md":"ad68631e7887c19c9c651d893413e4e6b73db933dd08d9285bb8b5daa1fd2030"
}
LOCAL={
 "controls/timing.py":"814468837b9e95c05aa0ac2da152dbdc5339e6f78b16d99bbcb6c77efcd0e93d",
 "critic/paper.py":"9ee3c5db15e34324f12844114c4fb494e416c8039904dba3d3d2384cae9c974d",
 "additional.py":"b3bd4eddb35bf865173825de9c492957ff465794e24aca2fb70813b26ac7d735",
 "screen_bounds.py":"2e9568db73727542b7239afa03a5594ebd202cc2e0c25d0bb5e1b354b33bbb4c",
 "tests.py":"541486107cf4e3f7a05e58e9599e46e6e5ad54495c833eecca2386e606277250",
}
FIELDS=set("operator_sha256 research_only lab_relative study worker_count simultaneous_window_ms start all_overlapped orders suite end python jobs".split())
ROW=set("began_ns began_utc code_sha256 cpu_ms finished_ns finished_utc folder name normalized_result_sha256 orders pid reference_equal reference_sha256 research_only wall_ms".split())
HASHES=("code_sha256","reference_sha256","normalized_result_sha256")


def need(ok,message):
    if not ok: raise ValueError(message)


def digest(raw):
    return sha256(raw).hexdigest()


def read(path,expected=None):
    need(path.resolve()==path and path.is_file(),"unavailable or aliased local file: "+path.name)
    buf=path.read_bytes()
    if expected is not None: need(digest(buf)==expected,"pinned source changed: "+path.name)
    return buf


def own(key):
    need(key in LOCAL,"unknown proof")
    f=HERE/key
    read(f,LOCAL[key])
    return runpy.run_path(str(f))


def previous():
    pins=json.loads(read(PREVIOUS/"Release.json",RELEASE))
    for key,value in pins.items(): read(PREVIOUS/key,value)
    return runpy.run_path(str(PREVIOUS/"verify.py"))


def route(receipt,controller):
    for suite,(name,program) in PATHS.items():
        if receipt in (name,"pulse33/operator/"+name):
            need(controller in (None,program,"pulse33/operator/"+program),"unregistered controller")
            return suite
    raise ValueError("choose only the fixed Nine.json or Ten.json")


def registered(raw,suite):
    tree=ast.parse(raw.decode("utf-8-sig"))
    assignment=[s for s in tree.body if isinstance(s,ast.Assign) and len(s.targets)==1 and
                isinstance(s.targets[0],ast.Name) and s.targets[0].id=="GROUPS"]
    need(len(assignment)==1 and type(assignment[0].value) is ast.Dict,"literal registry")
    d=assignment[0].value
    pairs=[(a.value,b.value) if type(a) is type(b) is ast.Constant else None
           for a,b in zip(d.keys,d.values)]
    need(pairs==list(JOBS[suite].items()),"registry change")
    suite_defs=[s.value for s in tree.body if isinstance(s,ast.Assign) and any(
                   isinstance(target,ast.Name) and target.id=="SUITES" for target in s.targets)]
    need(len(suite_defs)==1 and type(suite_defs[0]) is ast.Dict,"suite declaration")
    declarations=[ast.unparse(b) for a,b in zip(suite_defs[0].keys,suite_defs[0].values)
                  if type(a) is ast.Constant and a.value==suite]
    need(declarations==["tuple(GROUPS)"],"changed suite")
    if suite=="ten":
        need(any(isinstance(n,ast.Constant) and n.value==PINS["markets.py"] for n in ast.walk(tree)),
             "worker pin absent")


def shape(v,suite,report,original_jobs):
    schema=JOBS[suite]
    name,program=PATHS[suite]
    need(set(report)==FIELDS and report["study"]=="Pip concurrent local simulations"
         and report["suite"]==suite and report["lab_relative"] is True and
         type(report["worker_count"]) is int and report["worker_count"]==len(schema),"receipt shape")
    need(report["operator_sha256"]==PINS[program],"operator mismatch")
    need(v["membership"](report,{k:schema[k] for k in list(schema)[5:]},False)==schema,"incorrect roster")
    need([r["name"] for r in report["jobs"]]==list(schema),"unexpected or reordered job")
    for row in report["jobs"]:
        key=row["name"]
        need(set(row)==ROW and row["folder"]==schema[key],"changed job or folder")
        if key in NINE:
            need(all(row[field]==original_jobs[key]["sha256"][field] for field in HASHES),
                 "unreviewed replacement of historical job")
        else:
            need(row["code_sha256"]==PINS["paper/simulate.py"],"unapproved paper job")
    timing=v["owned"]("controls/clocks.py")["proof"](report)
    other=own("controls/timing.py")["proof"](report)
    need(timing["peak"]==other["peak"] and timing["swept_common_ns"]==other["common_ns"] and
         other["signed_margin_ns"]==timing["common_ns"],"timing disagreement")
    return {"clocks":timing,"independent":other}


def verify_nine(v):
    ref=read(OP/"Nine.json",PINS["Nine.json"])
    registered(read(OP/"markets.py",PINS["markets.py"]),"nine")
    supplied=v["parse"](ref)
    old=v["audit"](OP/"Nine.json",OP/"markets.py",[k+"="+NINE[k] for k in list(NINE)[5:]])
    need(old["receipt_sha256"]==digest(ref),"nine receipt changed")
    timings=shape(v,"nine",supplied,old["jobs"])
    data={}
    # Paths come only from the nine literal assignments above.
    for name,folder in NINE.items():
        job=old["jobs"][name]
        data[name]=v["parse"](read(STUDY/folder/"Result.json",job["sha256"]["reference_sha256"]))
    extra=own("additional.py")["audit"](data)
    return dict(suite="nine",receipt_sha256=digest(ref),controller_sha256=PINS["markets.py"],
                **timings,hashes={k:row["sha256"] for k,row in old["jobs"].items()},
                earlier={k:row["terminal"] for k,row in old["jobs"].items() if k in v["KNOWN"]},
                additional=extra,orders=0,privileges_verified=False,real_sales_verified=0,
                limitations=["Elapsed intervals only. Worker stdout and CPU concurrency are not independently observed.",
                    "Substudies reuse alternatives, prices and assumptions. There is no cumulative funding."]), old["jobs"]


def preflight():
    for name,value in PINS.items():
        raw=read(OP/name,value)
        if name=="ten.py": registered(raw,"ten")
    return dict(controller=PINS["ten.py"],worker=PINS["markets.py"],pinned_paper_inputs={
             k:v for k,v in PINS.items() if k not in ("ten.py","markets.py","Nine.json")})


def verify_ten(v,old_jobs):
    registration=preflight()
    raw=read(OP/"Ten.json")
    receipt=v["parse"](raw)
    times=shape(v,"ten",receipt,old_jobs)
    # No path is ever constructed from a dynamic receipt row.
    study=OP/"paper"
    jobs=receipt["jobs"]
    result,links=v["match"](jobs[-1],read(study/"simulate.py",PINS["paper/simulate.py"]),read(study/"Result.json"))
    book=own("critic/paper.py")["proof"](result)
    scope=own("screen_bounds.py")["audit"](result,receipt["start"])
    need(book["rows"]==12 and book["reported"]+book["withheld"]==12 and
         book["round_trips"]+book["blocked"]==book["reported"],"account reconciliation")
    return dict(suite="ten",receipt_sha256=digest(raw),registration=registration,
        unchanged_nine_sha256=PINS["Nine.json"],unchanged_earlier_jobs=list(NINE),
        **times,usquote=dict(sha256=links,terminal=book,screen=scope),
        orders=0,privileges_verified=False,real_sales_verified=0,
        limits="The new paper report is checked against the supplied receipt. No raw packets, provider or OS attestation.")


def main():
    cli=argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("receipt",nargs="?",default="Nine.json")
    cli.add_argument("--operator")
    args=cli.parse_args()
    suite=route(args.receipt,args.operator)
    v=previous()
    result,old_jobs=verify_nine(v)
    need(v["canonical"](result)==read(HERE/"NineProof.json"),"nine recheck changed")
    preflight()
    tests=own("tests.py")["run"](globals(),v,old_jobs)
    need(v["canonical"](tests)==read(HERE/"Tests.json"),"mutation or timing checks changed")
    if suite=="ten":
        result=verify_ten(v,old_jobs)
    print(v["canonical"](result).decode("ascii"))


if __name__=="__main__":
    try: main()
    except (KeyError,ValueError,TypeError,ArithmeticError,OSError,IndexError) as exc:
        raise SystemExit("Unverified receipt. "+str(exc)) from None
