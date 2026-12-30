"""PIP-332. Report retained synthetic decisions only. No wallet, call, approval or promotion interface."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path

SOURCE=Path(__file__).resolve().parent/"revised.py"
if sha256(SOURCE.read_bytes()).hexdigest()!="0ce8ed0834a70ca0fa23136205cc85cf922af6487bdc3b223ae675b7434ace3b":
    raise ValueError("Earlier correction changed")
REVISED=run_path(str(SOURCE))
example=REVISED["example"]


def assess(case):
    """Preserve the first reason, but never display a pair for an unknown record shape."""
    result=REVISED["assess"](case)
    if type(case) is dict and set(case)-REVISED["FIELDS"]:
        return dict(result,observed_legs=0,diagnostic_pair=False)
    return result
