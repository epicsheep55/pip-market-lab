"""Retain the first calculation. Reject contradictions in the observable summaries."""
from pathlib import Path
from runpy import run_path
from hashlib import sha256

ROOT = Path(__file__).resolve().parent
ORIGINAL = ROOT/"ruling.py"
if sha256(ORIGINAL.read_bytes()).hexdigest()!="88b28b56f5b77ebb9bc2a2e6686ff03767aaec20881eb0e25bf634ccb50f9671":
    raise ValueError("First implementation changed")
OLD=run_path(str(ORIGINAL))
FIRST=OLD["FIRST"]


def cases(packet,bounds):
    result=OLD["cases"](packet,bounds)
    for row in result["projected_rows"]:
        cycle=row["cycle"]
        screen=packet[cycle]
        c,rc=screen["counts"],screen["row_counts"]
        n=row["n"]
        if any(type(v) is not int or v<0 for v in rc.values()):
            raise ValueError("Invalid row census")
        ballots,yes=rc.get("ballots",0),rc.get("maximum_yes",0)
        if cycle==FIRST["cycle"]:
            same=(c["reports"],c["omissions"],ballots)
            if same!=(FIRST["counts"]["reports"],FIRST["counts"]["omissions"],sum(FIRST["vote_counts"])):
                raise ValueError("Opening publication has conflicting coverage")
        projected=screen.get("projected",True)
        if type(projected) is not bool:
            raise ValueError("Unknown projection match")
        minimum_holds=(int(row["matched"]!=n)+int(ballots!=12*n)+int(not projected))
        if type(c["holds"]) is not int or c["holds"]<minimum_holds:
            raise ValueError("Missing diagnostic hold")
        roles=sum(rc.get(k,0) for k in ("RUG_GUARD","MACRO_CHIEF","MIGRATION"))
        if (roles>yes*row["matched"] or yes>min(12,ballots) or ballots<12*row["risk_yes"]
                or row["preliminary"] and yes<3 or row["risk_yes"] and yes<2):
            raise ValueError("Unsubstantiated affirmative tally")
        if rc.get("pair_82",0)+row["pair_50"]>min(c["complete"],row["matched"]):
            raise ValueError("Contradictory amount counts")
    return result
