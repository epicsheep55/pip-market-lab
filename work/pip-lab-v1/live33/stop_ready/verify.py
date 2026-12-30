"""Read-only verification of hand-written models. No application imports, locks or launches."""
import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from generation import run as first_scan
from critic.module import run as file_race
from peer_drop.module import run as lifecycle

def run():
    if not __debug__:
        raise RuntimeError("Assertions required")
    result = lifecycle()
    return {"switch_source":"0e5b6b37", "generation":first_scan(), "marker":file_race(),
        "startup_cases":len(result["paths"]), "lock_conflicts":len(result["refused_busy"]),
        "direct_cleared_stop":not result["paths"]["direct_while_drained"]["stop"],
        "mixed_pair_controls":sum(not r["same"] for r in result["first_vs_ready"])}

if __name__ == "__main__":
    reference = run()
    assert reference == run()
    print(json.dumps(reference, sort_keys=True))
