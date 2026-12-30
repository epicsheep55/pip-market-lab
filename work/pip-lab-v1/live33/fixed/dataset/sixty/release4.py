"""Standalone v4 binding to the frozen v3 registration. No producer imports."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path

CODE = "c649862aeb6ae6d13737f9af40f22fbd14a40ae953da05776a1c734758d9387f"
BASE = "239799e009192971f195e54f9faa486ae86823e26712de73edb2bae11174cb9e"
AUDIT = "562365543e705b5c3b56de624709e3d885a0bd6538d4af7a89b727f32c17dbc5"


def expected(*, synthetic=False):
    here = Path(__file__).resolve().parent
    if (sha256((here/"release.py").read_bytes()).hexdigest() != BASE or
            sha256((here/"audit.py").read_bytes()).hexdigest() != AUDIT):
        raise ValueError("reviewer_binding")
    registration = run_path(str(here/"release.py"))["expected"](synthetic=synthetic)
    return dict(registration,code=CODE)
