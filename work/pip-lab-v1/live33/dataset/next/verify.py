"""Read-only proof for the separate PIP-468 follow-up and its sealed predecessor."""
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path
import sys


HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]
FIRST = "da775b928436855c92467c118df5759d88933bd80de2feec44f83d2e11a70052"
FIRST_CHECK = "17e035771c20d1c2c481fbc8c6d2f644abc9d8158a3e6a9a28a18ee482cb4e87"
DEPENDENCIES = "a62610c528eef214a280d1d27b00f0dd8fd5ba026823a304f679f7f1c3f52823"


def need(ok, message):
    if not ok:
        raise AssertionError(message)


def digest(path):
    need(path.is_file() and 0 < path.stat().st_size < 3_000_000, str(path))
    return sha256(path.read_bytes()).hexdigest()


def packed(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, allow_nan=False)


def prior():
    path = HERE.parent / "Result.json"
    check = HERE.parent / "verify.py"
    need(digest(path) == FIRST and digest(check) == FIRST_CHECK, "changed first receipt")
    old = json.loads(path.read_bytes())
    # Only the newly commissioned folder is outside the old release. Check
    # every original hash and all old computations, including any extra or
    # missing files elsewhere in the original folder. Pin new work separately.
    published = old["proof_sha256"]
    need(len(published) == 15 and all(digest(HERE.parent / k) == v for k,v in published.items()),
         "first inventory drift")
    class FirstTree(type(HERE)):
        def rglob(self, pattern):
            for candidate in Path(str(self)).rglob(pattern):
                if not candidate.is_relative_to(HERE):
                    yield candidate
    # Give the isolated first reader its original root with the new sibling
    # release excluded at enumeration time, before the old per-file size cap.
    rebuild = run_path(str(check))["build"]
    rebuild.__globals__["TEAM"] = FirstTree(HERE.parent)
    current = rebuild()
    need(packed(old) == packed(current), "first study changed")
    return len(published)


def get(name, method="check"):
    return run_path(str(HERE / (name + ".py")))[method]()


def build():
    need(__debug__ and sys.version_info[:2] == (3,12) and sys.flags.isolated
         and sys.flags.no_site and sys.dont_write_bytecode, "Use Python 3.12 -B -I -S")
    # Recheck the frozen observer inputs and exact application output bytes.
    need(digest(HERE / "Dependencies.json") == DEPENDENCIES, "trace commitment")
    need(digest(HERE / "FailedObserver-v1.txt") ==
         "7ec9d16060a520ded6e791c6e21d4b30aeebd297d4b436342ec48fc9ce0c26d8", "first observer")
    replica, raw = get("trace","trace")
    need(packed(replica) == packed(json.loads((HERE / "Dependencies.json").read_bytes())),
         "changed observations")
    need(all((HERE / path).read_bytes() == data for path,data in raw.items()), "raw field sequence")
    independent = get("coverage/check")
    need((independent["required_sha256"], independent["delta_fields_sha256"]) ==
         (replica["unique_fields_sha256"], replica["extension_fields_sha256"]), "field unions")
    for label in ("all", "booked", "unbooked"):
        a, b = replica[label], independent[label]
        need([a[x] for x in ("appointments","booked","hours","fields","extension_hours",
              "extension_fields","extension_appointments","extension_booked")] ==
             [b[x] for x in ("appointments","booked","required_keys","required_fields","delta_keys",
              "delta_fields","delta_appointments","delta_booked")], "independent mismatch " + label)
    need(replica["calls"] == 14808 and sum(replica["extension_calls_by_role"].values()) == 5640,
         "call count drift")
    need(replica["all"]["fields"] * 2 == replica["calls"] and
         independent["all"]["potential_keys"] == replica["possible_hours"] == 7340,
         "wrong denominator")
    flow = get("flow")
    need(packed(flow) == packed(json.loads((HERE / "Flow.json").read_bytes())), "flow changed")
    controls, causal, calendar = get("critic/check"), get("critic/causal"), get("coverage/prospective")
    need(controls["cases"]["projected"] == causal["verified"]["identical_admission"]
         == replica["all"]["appointments"] == 372, "counterexample scope")
    need(calendar["status"] == "HOLD" and calendar["records_required"] == 124656
         and not calendar["verified_future_records"], "prospective escalation")
    need(json.loads((HERE / "Prospective.json").read_bytes())["historical_calendar_receipt_sha256"]
         == digest(LAB / "relay128/dataset/Result.json"), "calendar receipt drift")
    owners = json.loads((HERE / "Owners.json").read_bytes())
    need(len(owners) == 3 and {r["id"]:r["file"] for r in owners}
         == {"dataset":"trace.py", "coverage":"coverage/check.py", "critic":"critic/causal.py"},
         "contributors")
    for name in ("Review.md","Handoffs.md","critic/Critique.md"):
        path = HERE / name
        for ref in re.findall(r"\]\(([^)]+)\)",path.read_text("utf-8")):
            target = (path.parent / ref).resolve()
            need(target.is_relative_to(LAB) and target.is_file(), "unresolved " + ref)
    files = {p.relative_to(HERE).as_posix(): digest(p) for p in sorted(HERE.rglob("*"))
             if p.is_file() and p != HERE / "Result.json" and "__pycache__" not in p.parts}
    # A 1.35 MB ordered field log exceeds the old verifier's file-size cap.
    # The prior study is read independently from its own original inventory.
    return {"id":"PIP-468-next", "original_receipt_sha256":FIRST, "original_verified_files":prior(),
            "proof_sha256":files, "dependency_receipt":DEPENDENCIES,
            "independent_timeline":independent,"field_omissions":controls,
            "suffix_challenge":causal, "calendar":calendar,
            "observed_field_calls":replica["calls"],"fresh_sales":0,"authorization":False}


if __name__ == "__main__":
    need(packed(build()) == packed(json.loads((HERE / "Result.json").read_bytes())), "receipt drift")
    print("PIP-468 PASS | sealed predecessor verified | 3,793 of 7,340 distinct hours | "
          "14,808 reads | 36 distinct extension-dependent sales | 0 fresh sales")
