"""Isolated read-through for a hypothetical tenth worker. Never opens either future data file."""
from hashlib import sha256
from pathlib import Path
import runpy
from types import FunctionType


def check():
    f=Path(__file__).resolve().with_name("verify.py")
    if sha256(f.read_bytes()).hexdigest()!="56e4f7e01dbc7973e8b82010f18f96aa3cf13ab55b35d8eeeba72390fd8bc0ad":
        raise ValueError("wrong verifier")
    a=runpy.run_path(str(f))
    v=a["previous"]()
    _,frozen=a["verify_nine"](v)
    bounds=a["preflight"]()
    root=a["OP"]
    need=a["need"]
    doc=a["own"]("critic/paper.py")["_fiction"](empty=True)
    doc.update(entry="2026-12-30T17:38:00.000000000Z",exit="2026-12-30T17:53:00.000000000Z",
               duration_ns=900_000_000_000,exit_passed=[],exit_counts={"missing":21})
    jobs=v["parse"](a["read"](root/"Nine.json",a["PINS"]["Nine.json"]))
    jobs.update(suite="ten",operator_sha256=bounds["controller"],worker_count=10)
    last=dict(jobs["jobs"][0],name="usquote",folder="operator/paper",pid=1+max(r["pid"] for r in jobs["jobs"]),
              code_sha256=bounds["pinned_paper_inputs"]["paper/simulate.py"])
    jobs["jobs"].append(last)
    for k in ("start","end"): jobs[k]=jobs[k].replace("T17:","T18:")
    for row in jobs["jobs"]:
        for k in ("began_utc","finished_utc"): row[k]=row[k].replace("T17:","T18:")
    def bind():
        buf=v["canonical"](doc)
        last.update(reference_sha256=a["digest"](buf+b"\n"),normalized_result_sha256=a["digest"](buf))
        return buf+b"\n"
    fake=bind()
    def only_memory(path,pin=None):
        if path==root/"Ten.json": return v["canonical"](jobs)
        if path==root/"paper/Result.json": return fake
        need(path==root/"paper/simulate.py" and pin==a["PINS"]["paper/simulate.py"],"unexpected test path")
        return a["read"](path,pin)
    # Same code object, separate globals. No substitution reaches the real file verifier.
    run=FunctionType(a["verify_ten"].__code__,{**a,"read":only_memory})
    result=run(v,frozen)
    need(result["independent"]["peak"]==10 and result["usquote"]["terminal"]["blocked"]==12,"empty portfolio")
    def reject():
        try: run(v,frozen)
        except ValueError: return
        raise ValueError("test accepted a changed receipt")
    fake+=b" "
    reject()
    doc["exit_counts"]={"missing":20}
    fake=bind()
    reject()
    doc["exit_counts"]={"missing":21}
    doc["rows"][0]["end"]="0.000000"
    fake=bind()
    reject()
    return dict(scope="isolation test only",actual_new_receipts=0,no_data_case=True,
                rejected=["changed physical bytes","rehashed missing denominator","rehashed blocked-account loss"])


if __name__=="__main__":
    print(check())
