"""Reproduce two limitations of the first frozen program using synthetic records."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path

HERE=Path(__file__).resolve().parent
FIRST="2bdb8d0fe7122fb09b682db579eaacf33e7cfe558b447769d5efd555c7fa4c0e"
FIXTURES="9cc8ebc1c7a5c2b3e6f7afb2d3550f585e178ab448d02372e280fe459785b2fb"


def probes(study):
    path=HERE/"initial.py"
    if sha256(path.read_bytes()).hexdigest()!=FIXTURES:
        raise ValueError("Initial fixtures changed")
    spec=run_path(str(path))
    sessions, event, bars=spec["SESSIONS"],spec["event"],spec["bars"]
    result={}
    for label,events,dates,prices in (
            ("true_first",[event(),event(point_in_time=1)],sessions,bars()),
            ("one_first",[event(point_in_time=1),event()],sessions,bars()),
            ("missing_session",[event()],sessions[:2]+sessions[3:],
             [r for r in bars() if r["session"]!=sessions[2]])):
        try:
            result[label]=study(events,dates,prices)
        except ValueError:
            result[label]="invalid"
    return result


def original():
    source=HERE.parent/"first/forward.py"
    if sha256(source.read_bytes()).hexdigest()!=FIRST:
        raise ValueError("Initial program changed")
    old=run_path(str(source))["study"]
    negative=probes(old)
    x=dict(program=FIRST,results=run_path(str(HERE/"initial.py"))["challenge"](old),negative=negative)
    if x!=json.loads((HERE/"Initial.json").read_bytes()):
        raise ValueError("Initial evidence changed")
    return negative
