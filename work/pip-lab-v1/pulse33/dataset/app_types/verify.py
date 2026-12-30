"""Three-way offline reconciliation for one frozen stock screen."""
from pathlib import Path
from hashlib import sha256
from runpy import run_path
import json,sys

ROOT=Path(__file__).resolve().parent

def need(test):
    if not test:
        raise AssertionError("frozen first-five mismatch")

def pins():
    return {x.relative_to(ROOT).as_posix():sha256(x.read_bytes()).hexdigest()
            for x in sorted(ROOT.rglob("*")) if x.is_file() and x!=ROOT/"Receipt.json" and x.suffix!=".pyc"}

def proof():
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.no_site and sys.flags.isolated)
    need(run_path(str(ROOT.parent/"mover_types/verify.py"))["verify"]()["symbols"]==34)
    c=run_path(str(ROOT/"audit.py"))
    first=(ROOT/"Classification.json").read_bytes()
    need(first==c["encode"]())
    main=json.loads(first)
    coverage=run_path(str(ROOT/"coverage/verify.py"))["check"]()
    critic=run_path(str(ROOT/"critic/verify.py"))["check"]()
    need(coverage["asof_utc"]==critic["late"]==main["screen_utc"])
    need(critic["early"]==main["earlier_screen_utc"] and critic["requested"]==main["requested_per_side"])
    status=[]
    top={}
    for side in c["SIDES"]:
        obs=main[side]
        ctrl=critic[side]
        need(obs["top_five"]==ctrl["first_five"]==coverage[side]["first_five"])
        top[side]=obs["top_five"]
        need(obs["previous_top_five"]==ctrl["prior_five"] and obs["screen_positions"]==ctrl["raw_positions"])
        need(obs["added_to_prefix"]==ctrl["added"] and obs["absent_from_prefix"]==ctrl["left"])
        need(obs["status_N_only"]==ctrl["normal_only"] and len(ctrl["normal_only"])==4)
        need(len(obs["skipped_before_fifth"])==obs["screen_positions"][-1]-5)
        need([r["symbol"] for r in obs["rows"] if r["kind"]=="warrant_form"]==ctrl["held_without_exact_name"])
        for row,other in zip(obs["rows"],coverage[side]["rows"],strict=True):
            kind="unmatched" if row["kind"]=="warrant_form" else row["kind"]
            need(other==dict(symbol=row["symbol"],kind=kind,line=row["nasdaq_line"],
                             status=row["financial_status"],position=row["screen_position"]))
            if row["financial_status"]=="D":
                status.append(row["symbol"])
    need(status==coverage["status_D"] and len(status)==7)
    need(main["adverse_screens_rejected"]==31)
    return dict(screen_digest=main["source_sha256"],asof_utc=main["screen_utc"],top_five=top,
                internally_ordered=True,exact_descriptions=31,unresolved_aliases=3,
                independent_reviewers=2,adverse_screens_rejected=31,broker_calls=0,orders=0,research_only=True,pins=pins())

def encode():
    return (json.dumps(proof(),indent=2,sort_keys=True,allow_nan=False)+"\n").encode("ascii")

def verify():
    data=(ROOT/"Receipt.json").read_bytes()
    o=json.loads(data)
    need(o["pins"]==pins() and encode()==data)
    return {k:v for k,v in o.items() if k!="pins"}

if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
