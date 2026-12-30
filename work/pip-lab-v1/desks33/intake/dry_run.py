"""Read one explicit local JSON file, print only counts, and never save it."""
import json
import os
from pathlib import Path, PureWindowsPath
from runpy import run_path
import stat
import sys


def _read_local(value, maximum):
    if (type(value) is not str or not value or not value.isprintable()
            or value.startswith(("//", "\\")) or ".." in PureWindowsPath(value).parts):
        raise ValueError("local file required")
    raw = Path(value)
    if (raw.suffix.lower() != ".json" or raw.drive and not raw.is_absolute()
            or ":" in value[len(raw.drive):] or raw.root and not raw.is_absolute()):
        raise ValueError("local JSON required")
    path = raw.absolute()
    if path.drive.startswith(("\\", "//")):
        raise ValueError("local volume required")
    for candidate in (*reversed(path.parents),path):
        if (candidate.is_reserved() or candidate.name.endswith((" ", "."))
                or candidate.is_symlink() or candidate.is_junction()):
            raise ValueError("direct local path required")
        attrs = candidate.lstat()
        if getattr(attrs, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError("no reparse points")
    if not stat.S_ISREG(attrs.st_mode) or attrs.st_size > maximum:
        raise ValueError("bounded regular file required")
    with path.open("rb") as stream:
        if not os.path.samestat(attrs, os.fstat(stream.fileno())):
            raise ValueError("changed local file")
        data = stream.read(maximum+1)
        if len(data)>maximum or len(data)!=attrs.st_size:
            raise ValueError("changed local size")
    return data


def main(argv):
    try:
        if len(argv) != 2:
            raise ValueError("two arguments required")
        api = run_path(str(Path(__file__).resolve().with_name("intake.py")))
        incoming = _read_local(argv[0],api["MAX_BYTES"])
        result = api["ingest"](api["previous_bytes"](),incoming,argv[1])
        counts = dict(prior_records=len(result["prior"]), pending_manual_review=len(result["review"]),
                      leads=len(result["leads"]), duplicates=len(result["duplicates"]),
                      verified_new=0, rejected_batches=0)
    except (ValueError, OSError, TypeError, OverflowError, RuntimeError):
        print('{"rejected_batches":1}')
        return 2
    print(json.dumps(counts,sort_keys=True,separators=(",",":")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
