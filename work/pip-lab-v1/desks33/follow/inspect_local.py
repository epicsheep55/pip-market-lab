"""Read the current gap report or one local pair of authorized CSV exports.

An explicit cutoff is intentionally unavailable at this command line.
"""
from datetime import UTC, datetime
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys


def _utc():
    return datetime.now(UTC)


def _stamp(value):
    return value.isoformat(timespec="microseconds").replace("+00:00","Z")


def _counts(report):
    windows = {country: dict(prior=w["first"]["day"], close=w["second"]["day"],
                             after=w["available_after_utc"],before=w["expires_utc"])
               for country,w in report["windows"].items()}
    return dict(status=report["status"],summary=report["summary"],cutoff=report["cutoff_utc"],
                windows=windows,orders=0,independently_verified=False,research_only=True)


def main(args):
    try:
        if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
                and sys.version_info[:2]==(3,12) and len(args) in (0,2)):
            raise ValueError("usage")
        env = run_path(str(Path(__file__).resolve().with_name("follow.py")))
        follow = env["follow"]
        before = _utc()
        if args:
            scan = env["LAB"]/"world33/operator/scan.py"
            if scan.resolve()!=scan or sha256(scan.read_bytes()).hexdigest()!=env["PINS"]["world33/operator/scan.py"]:
                raise ValueError("changed reader")
            read = run_path(str(scan))["read_export"]
            prices, roster = read(args[0]), read(args[1])
        else:
            prices, roster = None, None
        captured = _utc()
        report = follow(prices,roster,_stamp(captured))
        after = _utc()
        if not before<=captured<=after:
            raise ValueError("clock moved backwards")
        for observation in report["observations"]:
            if observation["pair"] is not None:
                expiry = report["windows"][observation["country"]]["expires_utc"]
                if after >= datetime.fromisoformat(expiry):
                    raise ValueError("elapsed observation window")
        output = _counts(report)
    except (ValueError, KeyError, OSError, RuntimeError, TypeError, ImportError, OverflowError):
        output = dict(status="rejected",summary=dict(denominator=20,observed=0,gap=10,
                      archive=6,risk_hold=4),orders=0,independently_verified=False,research_only=True)
    print(json.dumps(output,sort_keys=True,separators=(",",":")))
    return 2 if output["status"]=="rejected" else 0


if __name__=="__main__":
    sys.exit(main(sys.argv[1:]))
