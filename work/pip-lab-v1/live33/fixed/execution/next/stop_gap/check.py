"""PIP-332. Whole-fixture substitutions against the lead's isolated public decoder."""
from pathlib import Path
from runpy import run_path


def check(run):
    arithmetic = run_path(str(Path(__file__).with_name("first.py")))["check"]()
    prices = arithmetic["nominal_minimum"]
    sides = ["entry", "exit"]
    amounts = [prices[0][0], prices[0][1]]
    assert amounts == [500000, 496250]
    passed = crossed = wrong_pool = wrong_size = 0
    for program, other in (("legacy", "new"), ("new", "legacy")):
        clean = run(program=program)
        assert clean["source"] == "inert" and clean["full"] is True
        assert clean["reason"] == "verified" and clean["checks"] == sides
        assert clean["observed_inputs"] == amounts and len(clean["sent"]) == 2
        assert [list(item) for item in clean["decoded"]] == prices
        passed += 1
        for index, side in enumerate(sides):
            raw = amounts[index]
            cases = [
                (dict(program=other), "unsupported or inconsistent route preview", True),
                (dict(pool="B"), "route misses audited pool", False),
                (dict(qty=raw - 1), "partial or inconsistent route", False),
                (dict(qty=raw + 1), "partial or inconsistent route", False),
                (dict(qty=500000 if index else 820000), "partial or inconsistent route", False),
            ]
            for changes, reason, enters_decoder in cases:
                changed = []

                def edit(stage, body, alternate):
                    if stage != side:
                        return
                    changed.append(stage)
                    # Replace the whole pre-existing synthetic test fixture.
                    # Never inspect, emit or modify its opaque instruction fields.
                    replacement = alternate(**changes)
                    assert replacement is not body
                    assert replacement["inAmount"] == str(changes.get("qty", raw))
                    if "pool" in changes:
                        assert (replacement["routePlan"][0]["swapInfo"]["ammKey"]
                                != body["routePlan"][0]["swapInfo"]["ammKey"])
                    body.clear()
                    body.update(replacement)

                result = run(program=program, edit=edit)
                assert changed == [side] and result["source"] == "inert"
                assert result["full"] is False
                assert result["reason"] == side + " " + reason, (program, side, reason, result["reason"])
                assert len(result["sent"]) == index + 1
                assert result["observed_inputs"] == amounts[:index + 1]
                assert result["checks"] == sides[:index + int(enters_decoder)]
                assert [list(item) for item in result["decoded"]] == prices[:index]
                crossed += int("program" in changes)
                wrong_pool += int("pool" in changes)
                wrong_size += int("qty" in changes)
    assert (passed, crossed, wrong_pool, wrong_size) == (2, 4, 4, 12)
    return dict(complete_pairs=passed, distinct_programs=2, accepted_legs=4,
                amount_pairs=prices, crossed_program_rejections=crossed,
                pool_rejections=wrong_pool, amount_rejections=wrong_size,
                total_cases=passed+crossed+wrong_pool+wrong_size,
                synthetic_only=True, network_calls=0)
