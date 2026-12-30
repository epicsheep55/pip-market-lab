"""Read only a completed manual slot. Never call the collector."""
import json
from pathlib import Path
import runpy
import sys


def main():
    if not (sys.version_info[:2]==(3,12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__):
        raise SystemExit("Use Python 3.12 -B -I -S")
    if len(sys.argv)!=2 or sys.argv[1] not in ("early","late"):
        raise SystemExit("Expected early or late")
    state=runpy.run_path(str(Path(__file__).resolve().with_name("once.py")))
    try:
        proof=state["replay"](sys.argv[1])
    except (ValueError,OSError,TypeError,KeyError,OverflowError):
        print(json.dumps(dict(status="absent_or_unverified",orders=0,research_only=True)))
        return 1
    details=proof["pairing"]
    print(json.dumps(dict(slot=proof["slot"],status=proof["status"],asof=proof["asof"],
                          rows=proof["rows"],supported_closes=proof["supported_closes"],
                          candidates=len(details["candidates"]),reasons=details["reasons"],
                          verified_pairs=details["verified_pairs"],orders=0,research_only=True),
                     sort_keys=True))
    return int(proof["status"]=="withheld")


if __name__=="__main__":
    raise SystemExit(main())
