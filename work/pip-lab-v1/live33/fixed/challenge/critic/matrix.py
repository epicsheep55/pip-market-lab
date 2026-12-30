"""Replay one fixed set of simulated accounts against two frozen selectors.

This is independent of whether a later selector starts with earlier source text.
The archived v3 panel and its historical prefix assertion are left intact.
"""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
PANEL = "c0a2d940cdac3be32db970936f50054d0d5c954e2fc9674f23ecea611bb4cae5"
VERSIONS = {
    "selector_third.txt": "481c8ddec849aa9d7fb679fee06b4e734d4a18b28d9aeba4f40b348cccc7b882",
    "wrapper_current.txt": "5971191a017c54daf2e687e613dd99cd930a80f465fce3e1ca85bb72aae3567d",
}
VERIFIED = {"migration_source": "Solana finalized · PumpSwap"}


def load(path, expected):
    assert sha256((HERE / path).read_bytes()).hexdigest() == expected
    return runpy.run_path(str(HERE / path))


def verify():
    panel = load("panel.py", PANEL)
    probe = panel["probe"]
    rate = panel["TRUSTED"]
    states = list(panel["states"]())
    assert len(states) == len(set(k for k, _, _ in states)) == 109
    controls = [panel["snapshot"](funded=flag) for flag in (True, False)]
    results = {}
    for name, pin in VERSIONS.items():
        choose = load(name, pin)["preview_rate"]
        adverse = valid = absent = origins = vetoes = 0
        for label, book, options in deepcopy(states):
            for value in (rate, None):
                result = probe(choose, book, value, options=options, token_patch=VERIFIED)
                assert result == (None, []), (pin, label, value, result)
                adverse += 1
        for book in deepcopy(controls):
            assert book["reference_only"] is True and book["usdc_price"] != rate
            assert probe(choose, book, rate, token_patch=VERIFIED) == (rate, ["eligible", "priced"])
            valid += 1
            assert probe(choose, book, None, token_patch=VERIFIED) == (None, [])
            absent += 1
            for patch in ({}, {"migration_source": None}, {"migration_source": "unverified"},
                          {"migration_source": VERIFIED["migration_source"] + " "},
                          {"migration_source": True}):
                assert probe(choose, book, rate, token_patch=patch) == (None, [])
                origins += 1
            for value in (False, None, 1, "true"):
                assert probe(choose, book, rate, token_patch=VERIFIED, eligible=value) == (None, ["eligible"])
                assert probe(choose, book, rate, token_patch=VERIFIED, priced=value) == (
                    None, ["eligible", "priced"])
                vetoes += 2
        assert (adverse, valid, absent, origins, vetoes) == (218, 2, 2, 10, 16)
        results[name] = dict(sha256=pin, adverse_rejected_before_callbacks=adverse,
                             valid_selected=valid, absent_rejected=absent,
                             migration_source_rejected=origins, vetoes_enforced=vetoes)
    return dict(versions=results, same_states=len(states), requests=0, synthetic_only=True)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
