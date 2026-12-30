"""Frozen counterexample to deriving cause from a refusal class and message."""
from __future__ import annotations
import ast
from hashlib import sha256
import json
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace as Box


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
SOURCE = ROOT / "operator/trial02/data/entry_quotes.py"
DETAIL = ROOT / "field/routing/split_detail.py"
MESSAGE = "unsupported route split"


def need(condition):
    if not condition:
        raise AssertionError("split isolation failed")


class Refusal(Exception):
    pass


class Trap:
    """Only the original candidateSwaps comparison may reach this object."""
    def __init__(self, failure):
        self.failure = failure
        self.comparisons = self.formats = 0

    def __eq__(self, other):
        self.comparisons += 1
        raise self.failure

    def __repr__(self):
        self.formats += 1
        raise RuntimeError("synthetic private marker")

    __str__ = __repr__
    __bool__ = __repr__


def environment():
    return dict(Unavailable=Refusal, USDC="unit", WSOL="bridge", _DEXES={"dex": ("venue",)})


def isolated():
    raw = SOURCE.read_bytes()
    need(sha256(raw).hexdigest() == "2a9cc5c8f2da0fc25795e7eb3fc99097d5b32cc45952c008fe8d234224ead61c")
    defs = [n for n in ast.parse(raw).body if getattr(n, "name", "") in ("_raw", "_route")]
    need(len(defs) == 2)
    return ast.Module(defs, type_ignores=[])


def sample(bps, alternatives):
    candidate = Box(mint="sample", pair="pool", quote_mint="unit", dex_id="dex")
    info = dict(ammKey="pool", label="venue", inputMint="unit", outputMint="sample",
                inAmount="1", outAmount="1")
    step = dict(swapInfo=info, bps=bps, candidateSwaps=alternatives)
    return (candidate, dict(routePlan=[step]), "unit", "sample", 1, 1)


def check():
    env = environment()
    exec(compile(isolated(), "<isolated trial>", "exec"), env)
    need(sha256(DETAIL.read_bytes()).hexdigest() ==
         "d1c380a1ffc7434573cc3232632973e1076b2a9244eeda525badf262757863ca")
    detail = run_path(str(DETAIL))["split_detail"]
    borrowed = Refusal(MESSAGE)
    trap = Trap(borrowed)
    # A genuine wrong type and a synthetic same-named exception compare identically.
    for alternative in (False, trap):
        args = sample(10000, alternative)
        try:
            env["_route"](*args)
        except Refusal as exc:
            need(type(exc) is Refusal and exc.args == (MESSAGE,))
            need((exc is borrowed) == (alternative is trap))
            need(detail(args[1]["routePlan"][0]) == "candidates_type")
        else:
            raise AssertionError("fixture missed refusal")
    need(trap.comparisons == 1 and trap.formats == 0)
    return dict(equal_label_and_recovered_reason=2, explicit_branch_hits=1,
                naive_false_attributions=1, trap_formats=0, provider_calls=0)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))

