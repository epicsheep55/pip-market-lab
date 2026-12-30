"""Pure second guard. The expected pending event is fixed independently of all four snapshots."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model import bundle, encoded, plan


def gate(expected_i, proof_bytes, raw):
    """Only exact bytes for the fixed artificial sequence qualify, including key order."""
    if type(expected_i) is not int or not 1 <= expected_i <= 4:
        return None
    expected = bundle(expected_i)
    if type(proof_bytes) is not bytes or proof_bytes != encoded(expected):
        return None
    return plan(expected, raw)
