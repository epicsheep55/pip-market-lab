"""Frozen pre-observation checks only. No collector imports and no live packet reads."""
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
import sys

HERE=Path(__file__).resolve().parent


def file(name):
    return json.loads((HERE/name).read_bytes())


def local(name):
    return run_path(str(HERE/name))


def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    for name,digest in file("Seals.json").items():
        p=(HERE/name).resolve()
        assert p.is_relative_to(HERE) and sha256(p.read_bytes()).hexdigest()==digest,name
    owners=file("Owners.json")
    assert len(owners)==3 and {o["id"] for o in owners}=={"opportunity","critic","months"}
    assert len({o["task"] for o in owners})==len({o["file"] for o in owners})==3
    assert all((HERE/o["file"]).is_file() for o in owners)
    R=local("receipt.py")
    assert sha256((R["SOURCE"]/"Plan.md").read_bytes()).hexdigest()==R["PLAN"]
    assert sha256((R["SOURCE"].parent/"iex.py").read_bytes()).hexdigest()==R["RULES"]
    original=local("critic/evidence.py")["run"]()
    compared=local("critic/check.py")["run"]()
    size=local("months/size.py")["run"]()
    packets=local("controls.py")["run"]()
    assert original["synthetic_rows"]==compared["common_rows"]==194
    assert original["upstream"]["recent IEX"]==47 and original["paper_screen"]==41
    assert original["display_false_positives"]=={"spread":1,"age":1}
    assert original["malformed_rejected"]==13
    assert compared["crossed_cases"]==140 and sum(compared["status"].values())==334
    assert compared["status"]["pass"]==47 and compared["malformed_rejected"]==8
    assert size["invalid_size_rejections"]==20 and size["cast_false_admissions_total"]==6
    assert size["one_microshare_excess_rejections"]==3 and size["short_exit_end_usd"] is None
    assert size["sale_rerounding_false_admissions"]=={"whole":3,"five_places":3}
    assert packets["malformed_rejected"]==63 and packets["ordering_check"] and packets["held_exit"]
    assert not any(x["orders"] for x in (original,compared,size,packets))
    return dict(research_only=True,orders=0,observations=0,
                synthetic_rows=334,upstream_common=194,common_passing=41,
                expanded_passing=47,display_traps=2,malformed_packet_cases=63,
                size_rejections=20,false_int_casts=6)


if __name__=="__main__":
    def offline(event,args):
        if event.startswith(("socket.","subprocess.")) or event=="os.system":
            raise RuntimeError("offline only")
    sys.addaudithook(offline)
    print(json.dumps(run(),sort_keys=True))
