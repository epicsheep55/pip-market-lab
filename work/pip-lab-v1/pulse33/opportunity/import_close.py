"""Read an expressly authorized, projected single close from standard input."""
from datetime import datetime, UTC
import json
from pathlib import Path
import runpy
import sys


def load(payload, *, as_of_utc, permitted=False, documented_unit=None):
    """Pure parse step. The caller supplies an independent UTC cutoff."""
    base=Path(__file__).resolve().parent
    reader=runpy.run_path(str(base/"strict.py"))
    columns={name:name for name in reader["FIELDS"]}
    return reader["read_export"](payload,columns=columns,context={},
                                 as_of_utc=as_of_utc,permitted=permitted,
                                 documented_unit=documented_unit)


def main(args, stream, now):
    if len(args)!=3 or args[:2] != ["--private-research-permitted","--documented-unit"] or args[2] not in ("agorot","ILS"):
        print('{"status":"permission_and_documented_unit_required","orders":0}')
        return 2
    try:
        data=stream.read(8193)
        record=load(data,as_of_utc=now().strftime("%Y-%m-%dT%H:%M:%SZ"),
                    permitted=True,documented_unit=args[2])
    except (ValueError, OSError):
        print('{"status":"withheld","orders":0}')
        return 1
    print(json.dumps({"status":"unverified_private_projection","record":record},sort_keys=True))
    return 0


if __name__=="__main__":
    raise SystemExit(main(sys.argv[1:],sys.stdin.buffer,lambda:datetime.now(UTC)))
