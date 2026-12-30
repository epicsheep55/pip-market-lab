"""Read-only timing verification. Local Python 3.12 -B -I -S, no client or service."""
import hashlib
import json
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[1]
sys.path.insert(0, str(HERE))


def guard(event, args):
    if event.startswith(("socket.", "subprocess.", "os.system")):
        raise AssertionError(event)


def digest(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def build():
    import model as m
    peer = runpy.run_path(str(HERE / "peer_drop/module.py"))
    critic = runpy.run_path(str(HERE / "critic/module.py"))
    reference, boundaries = peer["run"](), critic["run"]()
    assert (reference["gap_ms"], reference["cap_ms"]) == (m.GAP, m.CAP)
    assert critic["METHODS"] == m.METHODS == "ABBABAABABBA"
    assert boundaries["position_squares"] == {"A":327, "B":323}
    assert boundaries["immediate"] == [[], [], ["mint"]]
    assert boundaries["common"] == [["mint"]]*3
    assert boundaries["older_sale"] == [[], ["sale"], ["sale"]]
    out = {}
    runs = {}
    count = 0
    for key, profile in m.CASES.items():
        runs[key] = m.calendar(profile)
        if key in ("one", "two", "fast", "slow"):
            runs[key + "_individual"] = m.calendar(profile, individual=True)
        if key == "backlog":
            runs[key + "_hard"] = m.calendar(profile, hard30=True)
    for key, (summary, hist) in runs.items():
        t = m.CASES[key.split("_individual")[0].split("_hard")[0]]
        assert len(hist) == 12
        assert "".join(d["method"] for d in hist) == m.METHODS
        for i,d in enumerate(hist):
            assert d["index"] == i+1
            assert d["start"] == (max(hist[i-1]["finished"], hist[i-1]["start"]+30000) if i else 0)
            assert d["finished"] <= 1800000
            assert len(d["rows"]) <= t.n
            if not d["phase"]:
                assert d["fresh"] == d["timely"] == d["raw"] == 0
                continue
            assert d["phase"] < d["start"]+30000
            assert all(b-a >= 350 for a,b in zip(d["pages"],d["pages"][1:]))
            previous = d["price"]
            for row in d["rows"]:
                for start in row["starts"]:
                    assert start >= previous + 2125
                    previous = start
                if row["timely"]:
                    a,b = row["starts"]
                    assert critic["formation"]((a-d["phase"])*10**6, (b-d["phase"])*10**6,
                                               (row["finished"]-d["phase"])*10**6)
                if row["fresh"]:
                    assert row["timely"] and row["until"] >= d["finished"]
                    for stamp in row["starts"]:
                        age = (d["finished"]-stamp)*10**6
                        assert critic["valid"]("quote", age, age)
            if key.split("_individual")[0] in ("one","two","fast","slow"):
                calc = peer["simulate"](t.n, t.leg, individual=key.endswith("individual"),
                            prior_due=max(0,d["price"]+2125-d["phase"]))
                starts = [leg-d["phase"] for r in d["rows"] for leg in r["starts"]]
                assert calc["starts_ms"] == starts and calc["elapsed_ms"] == d["finished"]-d["phase"]
                assert (calc["completed"],calc["within_cycle"]) == (d["raw"],d["timely"])
                count += 1
        rounds = [[sum(d["fresh"] for d in hist[j:j+4] if d["method"]==x) for x in "AB"]
                  for j in (0,4,8)]
        out[key] = dict(**{k:v for k,v in summary.items() if k!="hold"},
                    hold=[[i,why] for i,why in summary["hold"].items()],
                    by_round_AB=rounds, by_position=[d["fresh"] for d in hist],
                    finish_by_position=[d["finished"]-d["start"] for d in hist])
    assert count == 96
    h = runs["fast"][1]
    assert [d["phase"]-d["start"] for d in h] == [2950,2950,2950,3000,3000,2950,3050,3000,2950,3050,3000,2950]
    assert [r["finished"] for r in h[0]["rows"]] == [5350,9600,13850]
    assert [d["price"]-d["start"] for d in h] == [1000]*12
    assert out["fast"]["listings"]==[1,4,7,10]
    assert out["fast"]["completed"]==[36]*3 and out["slow"]["completed"]==[24]*3
    assert out["slow_individual"]["completed"]==[36,24,24]
    assert out["slow"]["seats"]==[12,12,0]
    for k in ("mint","price","sale"):
        assert out["old_"+k]["completed"]==[24,24,0]
        assert all(d["rows"][-1]["status"]==k+" expired" for d in runs["old_"+k][1])
    assert out["review_delay"]["completed"]==[36,36,0]
    assert out["cooldown1"]["by_round_AB"] == [[3,0],[6,6],[6,6]]
    assert out["cooldown4"]["by_round_AB"] == [[3,6],[3,3],[6,6]]
    assert out["gecko"]["by_position"] == [0,0,0,2,2,2,1,1,1,2,2,2]
    assert out["backlog"]["total_ms"]==438000 and out["backlog_hard"]["completed"]==[12,12,0]
    return dict(shadow_only=True, order=m.METHODS, independent_queue_matches=count, critic=boundaries,
               columns=["formed", "inside_common_cutoff", "still_valid_at_common_review"],
               traces=out, fast_first=h[0], slow_first=runs["slow"][1][0])


def verify():
    if not __debug__ or not sys.dont_write_bytecode or not sys.flags.isolated or not sys.flags.no_site:
        raise RuntimeError("use -B -I -S without optimization")
    if sys.version_info[:2] != (3,12):
        raise RuntimeError("use Python 3.12")
    pins = json.loads((HERE/"Pins.json").read_text(encoding="utf-8"))
    for key, val in pins.items():
        assert digest(FIXED/key)==val, key
    owners = json.loads((HERE/"Owners.json").read_text(encoding="utf-8"))
    assert {o["id"] for o in owners}=={"robustness","critic","peer_drop"}
    for owner in owners:
        for f in [owner["file"],*owner["support"]]:
            assert (HERE/f).is_file()
    result = build()
    assert result==json.loads((HERE/"Result.json").read_text(encoding="utf-8"))
    print("Verified",len(result["traces"]),"timing cases, 96 queue matches and",
          result["critic"]["edges"],"clock boundaries. No market observations.")


if __name__=="__main__":
    sys.addaudithook(guard)
    verify()
