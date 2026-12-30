"""Apply the synthetic cases fixed in Expected.json to the lead's pinned reader."""
from pathlib import Path
from runpy import run_path
import json

HERE = Path(__file__).resolve().parent
ref = run_path(str(HERE / "oracle.py"))
digest, ensure = ref["digest"], ref["ensure"]
SOURCE = HERE.parent / "replay.py"
PIN = "2e0a8c2586351f96876eb635015b67f13ddcbb1269e24aef6e95b591a87e2eec"
EXPECTED = "b9cd046986bb1b05b46664958af7353475abce1842a725a320123340ef9335fc"


def verify():
    ensure(digest(SOURCE) == PIN and digest(HERE/"Expected.json") == EXPECTED, "changed input")
    expected = json.loads((HERE/"Expected.json").read_bytes())
    ensure(ref["reference"]() == expected, "changed first calculation")
    fn = run_path(str(SOURCE))["decide"]
    observed = ref["run"](fn)
    observed.update(sha256={"replay.py":PIN, "Expected.json":EXPECTED, "against.py":digest(Path(__file__))})
    observed["agreement"] = all(observed[k] == expected[k] for k in expected if k != "sha256")
    ref["save"](HERE/"Challenge.json", observed)
    ensure(observed["agreement"] and not observed["discrepancy_count"], "see retained discrepancies")


if __name__ == "__main__":
    verify()
