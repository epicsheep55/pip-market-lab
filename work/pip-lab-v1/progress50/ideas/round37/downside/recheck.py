"""Run the two unchanged synthetic probes against the frozen replacement."""
import io
import json
from contextlib import redirect_stdout
from hashlib import sha256
from pathlib import Path
from runpy import run_path


folder = Path(__file__).resolve().parent
peer = folder.parent / "breadth"


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


freeze = peer / "Freeze.json"
assert digest(freeze) == "21c2881db1534effbf701bd8df798a56e6271d02dc9e27397058a20c16bdc9fd"
expected = json.loads(freeze.read_text(encoding="utf-8"))["programs"]["gate.py"]
assert digest(peer / "gate.py") == expected
assert digest(folder / "Pins.txt") == "80cadd693de82cad9ad540382620f97e40c31118d8ab13cce2235ed107d48914"
for line in (folder / "Pins.txt").read_text(encoding="utf-8").splitlines()[1:]:
    original, name = line.split()
    path = peer / "initial-gate.txt" if name == "../breadth/gate.py" else folder / name
    assert digest(path) == original
    print(path.name, original)

for name in ("test.py", "exponents.py"):
    output = io.StringIO()
    with redirect_stdout(output):
        result = run_path(str(folder / name))
    lines = output.getvalue().splitlines()
    assert lines[0] == "gate SHA-256 " + expected
    if name == "test.py":
        assert len(result["checks"]) == len(set(result["checks"])) == 158
    else:
        assert lines[1:] == [f"Decimal exponent {x} matched" for x in (0, 500000, -500000)]
    print(output.getvalue(), end="")
assert digest(peer / "gate.py") == expected
