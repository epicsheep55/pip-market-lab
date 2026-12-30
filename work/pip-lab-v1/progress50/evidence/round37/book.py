"""File-backed synthetic one-use test. No official registry or outcomes are ever read."""
from hashlib import sha256
import json
import os
from pathlib import Path
import re
from runpy import run_path

_ROOT = Path(__file__).resolve().parent
_REHEARSE = run_path(str(_ROOT/"admission.py"))["rehearse"]
_HEADER = b'{"kind":"rehearsal-v1","synthetic":true}\n'


def _where(folder):
    if (not isinstance(folder,Path) or folder.parent != _ROOT or folder.resolve() != folder
            or not re.fullmatch(r"trial_[A-Za-z0-9_-]{4,}",folder.name) or not folder.is_dir()):
        raise ValueError("Only an isolated local test directory may be used")
    return folder


def _append(folder,index,body):
    # Exclusive create resolves two competing uses of the same next position.
    # A partial file is deliberately retained. It cannot be accepted on reload.
    name = folder/f"{index:08d}.slot"
    try:
        with name.open("xb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        raise ValueError("Reservation conflict. Re-read the retained records.") from None
    if name.read_bytes() != body:
        raise ValueError("Incomplete reservation")
    return sha256(body).hexdigest()


def _encode(previous, spec):
    value = dict(previous=previous, synthetic=True, reservation=spec)
    return (json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()


def begin(folder):
    """An isolated rehearsal must start empty. Never clear or reset an old book."""
    folder = _where(folder)
    if any(folder.iterdir()):
        raise ValueError("This test directory is already in use")
    return _append(folder,0,_HEADER)


def reserve(folder,head,spec):
    """Read the complete history afresh, require the last receipt, and append without deletion."""
    folder = _where(folder)
    names = sorted(folder.iterdir())
    if not names or type(head) is not str:
        raise ValueError("Missing initial record or last receipt")
    prior, previous = [], None
    for index,path in enumerate(names):
        if (path.name != f"{index:08d}.slot" or path.resolve() != path or not path.is_file()
                or path.stat().st_size > 2048):
            raise ValueError("Unexpected or missing rehearsal record")
        data = path.read_bytes()
        if index == 0:
            if data != _HEADER:
                raise ValueError("Unexpected file header")
        else:
            record = json.loads(data)
            if (type(record) is not dict or "reservation" not in record
                    or data != _encode(previous,record["reservation"])):
                raise ValueError("Interrupted or inconsistent history")
            prior.append(record["reservation"])
        previous = sha256(data).hexdigest()
    if previous != head:
        raise ValueError("Missing, extra or changed reservation since last receipt")
    result = _REHEARSE(spec,prior)
    if result["available"]:
        head = _append(folder,len(names),_encode(head,result["next_prior"][-1]))
    return dict(result,head=head)
