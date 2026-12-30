"""One-hour synthetic publication delay using exact archived opportunity times."""
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
import json
from pathlib import Path
from runpy import run_path

HERE = Path(__file__).resolve().parent
tool = run_path(str(HERE/"oracle.py"))
digest, ensure = tool["digest"], tool["ensure"]
PINS = {"Archive.json":"ca7019de7dad328405bb3bd4402adf416818ed5e637c3bc51737bebb95658c2f",
        "Challenge.json":"ead503d16718a0c134eefe622b65e53f8fa163a8632d1fb9dd263b43e83e18a7",
        "../Coverage.json":"46514ab5c777bf937e485e8b31d3d5d0d8088d33cd947c014ee6a1e82e9b253b",
        "../replay.py":"2e0a8c2586351f96876eb635015b67f13ddcbb1269e24aef6e95b591a87e2eec"}


def run():
    ensure(all(digest(HERE/k)==h for k,h in PINS.items()), "changed inputs")
    decide = run_path(str(HERE.parent/"replay.py"))["decide"]
    paths = json.loads((HERE.parent/"Coverage.json").read_bytes())["paths"]
    data = json.loads((HERE/"Archive.json").read_bytes())
    history = defaultdict(lambda: deque(maxlen=5))
    summary = {p:Counter(decisions=0,states_changed=0,skip_flags_changed=0)
               for p in ("explore","validation","later")}
    affected = []
    unknown = []
    for phase, total in summary.items():
        for path, item in paths.items():
            if not path.endswith("/"+phase):
                continue
            for current in item["events"]:
                queue = history[(current["group"],current["arm"],current["size"])]
                t = current["decision"]
                total["decisions"] += 1
                ensure(decide(queue,current) == current["gate"], "original mismatch")
                delayed = [r if r["closed"] is None else r | {"closed":r["closed"]+3600} for r in queue]
                delayed_gate = decide(delayed,current)
                expected = current["gate"]
                if expected in ("keep","skip") and max(r["closed"] for r in queue)+3600 >= t:
                    expected = "unavailable"
                ensure(expected == delayed_gate, "one-hour cutoff mismatch")
                if delayed_gate != current["gate"]:
                    total["states_changed"] += 1
                    total["skip_flags_changed"] += current["gate"] == "skip"
                    affected.append(dict(path=path,decision_utc=datetime.fromtimestamp(t,timezone.utc).isoformat(),
                                         original=current["gate"],delayed=delayed_gate,
                                         prior_exit_kinds=[r["kind"] for r in queue if r["closed"]+3600>=t]))
                if current["kind"]=="unpriced" and phase=="later":
                    ensure(item["original_unresolved"] and current["net"] is None, "missing sale hidden")
                    unknown.append(dict(path=path,original_unresolved=True,filter=current["gate"]))
                queue.append(current)
    changes = [r for rows in data["canceled_following_slots"].values() for r in rows if r["changed"]]
    ensure(len(changes)==5 and all(r["recorded_net_micro_usd"]<0 for r in changes), "changed sales")
    ensure(sum(v["decisions"] for v in summary.values()) == data["compared_events"], "coverage count")
    return dict(scope="Hypothetical delay only. Actual delivery latency is unavailable.",
                hypothetical_publication_delay_seconds=3600, by_phase=summary,
                changed=affected, missing_later_exits=unknown,
                canceled_omission_affected_sales=len(changes),
                canceled_omission_affected_original_net_micro_usd=sum(x["recorded_net_micro_usd"] for x in changes),
                sha256=PINS | {"delivery.py":digest(Path(__file__)), "Delivery.md":digest(HERE/"Delivery.md")})


if __name__ == "__main__":
    tool["save"](HERE/"Delivery.json",run())
