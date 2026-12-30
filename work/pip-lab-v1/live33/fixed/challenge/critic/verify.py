"""Reuse the exact first two adverse panels against the third pure selector.

The public rate is a synthetic upstream assumption here. No wrapper or
request is run. Positive controls guard against a selector rejecting everything.
"""
from hashlib import sha256
import json
from pathlib import Path
import runpy

HERE = Path(__file__).resolve().parent
PIN = "481c8ddec849aa9d7fb679fee06b4e734d4a18b28d9aeba4f40b348cccc7b882"
LABEL = "Solana finalized · PumpSwap"


def verify():
    first = runpy.run_path(str(HERE / "panel.py"))
    original = first["verify"]()
    source = HERE / "selector_third.txt"
    payload = source.read_bytes()
    assert sha256(payload).hexdigest() == PIN
    assert (first["ROUTING"] / "select_preview.py").read_bytes().startswith(payload)
    select = runpy.run_path(str(source))["preview_rate"]
    probe = first["probe"]
    rate = first["TRUSTED"]
    token = {"migration_source": LABEL}
    count = 0
    for name, state, options in first["states"]():
        for value in (rate, None):
            result, called = probe(select, state, value, options=options, token_patch=token)
            assert result is None and not called, (name, value, called)
            count += 1
    assert count == original["second"]["adverse_checks"] == 218

    valid, absent, invalid_source, callback_vetoes = 0, 0, 0, 0
    for funded in (True, False):
        state = first["snapshot"](funded=funded)
        assert state["funded"] is funded and state["reference_only"] is True
        assert state["usdc_price"] != rate
        assert probe(select, state, rate, token_patch=token) == (rate, ["eligible", "priced"])
        valid += 1
        assert probe(select, state, None, token_patch=token) == (None, [])
        absent += 1
        for patch in ({}, {"migration_source": None}, {"migration_source": LABEL + " "},
                      {"migration_source": "unverified"}, {"migration_source": True}):
            assert probe(select, state, rate, token_patch=patch) == (None, [])
            invalid_source += 1
        for denied in (False, None, 1, "true"):
            assert probe(select, state, rate, token_patch=token, eligible=denied) == (None, ["eligible"])
            assert probe(select, state, rate, token_patch=token, priced=denied) == (
                None, ["eligible", "priced"])
            callback_vetoes += 2
    return dict(selector=PIN, first_failed_valid_shape=original["first_failed_valid_empty_list"],
                second_adverse_selected=len(original["second"]["selected"]),
                adverse_checks=count, adverse_selected=0, valid_selected=valid,
                absent_rate_held=absent, migration_source_held=invalid_source,
                callback_vetoes_preserved=callback_vetoes, reference_marker_unchanged=True,
                synthetic_only=True, requests=0, fresh_sales=0)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
