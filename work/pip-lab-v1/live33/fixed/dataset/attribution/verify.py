"""Recheck the unapplied source diff and all synthetic evidence under isolated Python."""
from hashlib import sha256
import ast
import json
from pathlib import Path
from runpy import run_path
import sys

HERE = Path(__file__).resolve().parent
S=run_path(str(HERE/"stage.py"))
need=S["need"]


def run(name):
    return run_path(str(HERE/(name+".py")))["check"]()


def directions(observable):
    # Exercise the precise hook expression including malformed endpoint choices.
    # A hostile object must never enter the equality or truth checks.
    class Poison:
        def __eq__(self, other):
            raise AssertionError("unexpected comparison")
    hook=compile(ast.parse(S["HOOK"]),"<branch>","exec")
    unit="fictional-unit"
    args=((unit,"T","entry_candidate_both3"),("T",unit,"exit_candidate_both3"),
          (unit,unit,"unknown"),("T","V","unknown"),
          (Poison(),unit,"unknown"),(unit,Poison(),"unknown"))
    for src,dst,wanted in args:
        env={"_note_split":observable["_note_split"], "step":dict(bps=0,candidateSwaps=[None]*3),
             "audited":True,"src":src,"dst":dst,"USDC":unit}
        with observable["capture_split"]() as codes:
            exec(hook,env)
        need(codes==[wanted])
    return len(args)


def result():
    need(__debug__ and sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode)
    patch=(HERE/"entry_quotes.patch").read_bytes()
    need(S["patch"]()==patch)
    digest=sha256(patch).hexdigest()
    need(digest=="1498a544485e919a912ec57b94ca924b2dfb20ffcae0a18a88ea4e4d1cb11fdd")
    helper=S["scope"]()
    result=dict(unapplied=True, source_sha256=S["PIN"], patch_sha256=digest,
                source_restored_after_removing_observer=True, direction_controls=directions(helper),
                isolated_pairs=run("lead/pairs"), branch_tests=run("coverage/check"),
                same_message_disproof=run("critic/failed"), isolation_tests=run("critic/check"),
                historical_subtypes_recovered=0, raw_payloads_exported=0,
                network_requests=0, candidate_schema_changed=False)
    need(result["isolated_pairs"]["frozen_reader_comparisons"]==28)
    need(result["branch_tests"]["preserved"]==72 and result["branch_tests"]["split"]==50)
    need(result["same_message_disproof"]["naive_false_attributions"]==1)
    need(result["isolation_tests"]["allowlisted_codes"]==29)
    return result


def encoded():
    return (json.dumps(result(),sort_keys=True,indent=2,allow_nan=False)+"\n").encode()


def verify():
    owners=json.loads((HERE/"Owners.json").read_bytes())
    need([p["id"] for p in owners]==["dataset","coverage","critic"])
    need(all(set(p)=={"id","task","file"} and (HERE/p["file"]).is_file() for p in owners))
    raw=(HERE/"Result.json").read_bytes()
    need(raw==encoded())
    return {"verified":True, "applied":False, "sha256":sha256(raw).hexdigest()}


if __name__=="__main__":
    print(json.dumps(verify(),sort_keys=True))
