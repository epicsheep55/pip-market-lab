"""No network. Compare the unchanged test corpus against separately pinned reader versions."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
from http.client import parse_headers
from io import BytesIO
import json,sys

ROOT=Path(__file__).resolve().parent
V2=ROOT.parent/"v2"
PIN="5b1a83c7ac9fa479721a15abebe23433fefb5cfaea9f162ae90bbcf9b05e99f6"
V2_RECEIPT="79c7d7c5cff34b26aa3330ec665d2d43f997374170b8cf43bb133303682c9593"

def need(x):
    if not x:
        raise AssertionError("v3 reader audit mismatch")

def signatures():
    files=[x for x in ROOT.iterdir() if x.is_file() and x.name!="Receipt.json"]
    for name in ("coverage","critic"):
        files.extend(x for x in (ROOT/name).iterdir() if x.is_file())
    return {x.relative_to(ROOT).as_posix():sha256(x.read_bytes()).hexdigest() for x in sorted(files)}

def full_quote_retest():
    # Reuse the independent v2 synthetic assertions verbatim. The original runner
    # derives the candidate path from its own file. Bind the private module copy
    # to the v3 directory and hash without touching either file or earlier result.
    case=run_path(str(V2/"coverage/verify.py"))["check"]
    case.__globals__.update(PIN=PIN,__file__=str(ROOT/"coverage/verify.py"))
    got=case()
    original=json.loads((V2/"Receipt.json").read_bytes())["quotes"]
    need(got==dict(original,adapter_sha256=PIN) and got["single_cases"]==77)
    return got

def encoding_boundary():
    # Supplement the mocked response with Python's real, in-memory field parser.
    test=run_path(str(ROOT/"critic/verify.py"))
    adapter=test["_compile"](ROOT/"Candidate.txt",PIN)
    results=[]
    for suffix in (b" ",b"\t",b"\xa0",b"\x0b",b"\x0c",b"\x85"):
        q=test["_Response"](test["Q"])
        wire=(b"Content-Type: application/json\r\nContent-Encoding: identity"+suffix+
              b"\r\nContent-Length: "+str(len(test["Q"])).encode("ascii")+b"\r\n\r\n")
        q.headers=parse_headers(BytesIO(wire))
        state,reply=test["_call"](adapter,[q,test["_Response"](test["N"])])
        accepted="unavailable" not in reply["quotes"]
        need(state.sends==1+int(accepted))
        results.append(accepted)
    need(results==[True]*6)
    return dict(normal_whitespace_accepted=2,extra_whitespace_accepted=4)

def proof():
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site)
    sig=signatures()
    need(sig["Candidate.txt"]==PIN and sha256((V2/"Receipt.json").read_bytes()).hexdigest()==V2_RECEIPT)
    need(run_path(str(V2/"verify.py"))["verify"]()["findings"]=="duplicate_mime_hold")
    news=run_path(str(ROOT/"news.py"))["check"]()
    full=full_quote_retest()
    quotes=run_path(str(ROOT/"coverage/verify.py"))["check"]()
    requests=run_path(str(ROOT/"critic/verify.py"))["check"]()
    need(news["source"]==full["adapter_sha256"]==quotes["adapter_sha256"]==requests["source_sha"]==PIN)
    need(requests["total"]==142 and requests["replayed"]==118 and quotes["synthetic_packets"]==36)
    need(quotes["marker_disclosures"]==0 and news["article_marker_emissions"]==0)
    return dict(research_only=True,network_calls=0,orders=0,account_reads=0,adapter_sha256=PIN,
                media_ambiguity_reproduced=False,private_markers_emitted=0,terminal_prices_intended=True,
                encoding_whitespace_caveat=encoding_boundary(),
                independent_encoding=run_path(str(ROOT/"critic/boundary.py"))["check"](),
                news=news,quote_parity=full,
                quote_containment=quotes,transport=requests,pins=sig)

def encode():
    return (json.dumps(proof(),sort_keys=True,indent=2,allow_nan=False)+"\n").encode("ascii")

def verify():
    data=(ROOT/"Receipt.json").read_bytes()
    obj=json.loads(data)
    need(obj["pins"]==signatures() and data==encode())
    return {k:v for k,v in obj.items() if not isinstance(v,dict)}

if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
