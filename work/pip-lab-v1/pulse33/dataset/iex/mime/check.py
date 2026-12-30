"""An in-memory paired-request test for the revised MIME declaration policy."""
from pathlib import Path
from runpy import run_path
import json

HERE=Path(__file__).resolve().parent
POSITIVE=(
 ("application/json",),
 ("application/json; charset=utf-8",),
 ("application/json;charset=UTF-8",),
 ('Application/JSON; charset="utf-8"',),
 ('application/json ; charset = "UTF-8"',),
)
NEGATIVE=(
 (),("text/plain",),("application/json","text/plain"),("text/plain","application/json"),
 ("application/json","application/json"),("application/json",""),("application/json, text/plain",),
 ("application/json; charset=utf-8, text/plain",),("application/json; charset=utf-8; charset=ascii",),
 ("application/json; charset=iso-8859-1",),("application/json; charset=utf-16",),
 ('application/json; charset="utf-8", text/csv',),("application/json; charset=utf-8; extra=abc",),
 ('application/json; charset="utf-8',),('application/json; charset=utf-8"',),
)

def probe(source,expected):
    ctx=run_path(str(HERE.parent/"v2"/"critic"/"verify.py"))
    program=ctx["_compile"](source,expected)
    response=ctx["_Response"]
    passed=[]
    held=[]
    for stage,name in enumerate(("quotes","news")):
        for index,fields in enumerate(POSITIVE+NEGATIVE):
            replies=[response(ctx["Q"]),response(ctx["N"])]
            body=[ctx["Q"],ctx["N"]][stage]
            replies[stage]=response(body,mime=fields[0] if fields else None,
                                    extras=[("Content-Type",v) for v in fields[1:]])
            state,result=ctx["_call"](program,replies)
            admitted="unavailable" not in result[name]
            if state.sends!=(2 if admitted else stage+1):
                raise ValueError("wrong request count")
            if index>=len(POSITIVE) and admitted:
                passed.append([name,index-len(POSITIVE)])
            elif index<len(POSITIVE) and not admitted:
                held.append([name,index])
    return dict(negative_admitted=passed,positive_held=held,expected_negative=2*len(NEGATIVE),
        expected_positive=2*len(POSITIVE),network_calls=0)


def check():
    v2=HERE.parent/"v2"/"Candidate.txt"
    result=probe(v2,"b04feb209cce874acb8f6328408bc478f6d8e9c89ac1229f8b2f2f512f512391")
    if result["positive_held"] or result["negative_admitted"]!=[[k,i] for k in ("quotes","news") for i in (2,4,5,7,8,9,10,11,12,13,14)]:
        raise AssertionError("unexpected policy delta")
    return result

if __name__=="__main__":
    print(json.dumps(check(),sort_keys=True))
