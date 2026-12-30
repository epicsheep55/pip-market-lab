"""Separate representational limit probe. Never a claim about observed prices."""
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from runpy import run_path

code = Path(__file__).resolve().parents[1] / "breadth" / "gate.py"
evaluate = run_path(str(code))["evaluate"]
print("gate SHA-256", sha256(code.read_bytes()).hexdigest())
symbols = ("BNB", "BTC", "ETH", "SOL", "TAO", "XRP", "ZEC")
for exponent in (0, 500000, -500000):
    one = Decimal(f"1e{exponent}")
    two = Decimal(f"2e{exponent}")
    paths = {s: (one,) * 167 + (two,) for s in symbols}
    paths[symbols[0]] = (two,) * 167 + (one,)
    try:
        result = evaluate(paths)
    except ArithmeticError as error:
        print("Decimal exponent", exponent, "raised", type(error).__name__)
    else:
        assert result == dict(risers=6, decliners=1, lowest=0, ties=1, symbol=symbols[0])
        print("Decimal exponent", exponent, "matched")
