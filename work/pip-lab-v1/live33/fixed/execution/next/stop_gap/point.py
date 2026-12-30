"""PIP-332. Whole synthetic replies for the requested point versus a different one."""


def check(run):
    # Compare only public routing and price fields. Do not inspect or alter opaque bytes.
    fields = ("inputMint", "outputMint", "inAmount", "outAmount", "otherAmountThreshold",
              "slippageBps", "priceImpactPct", "swapMode", "routePlan")
    legs = ["entry", "exit"]
    controls = held = 0
    for program in ("legacy", "new"):
        clean = run(program=program)
        assert clean["full"] is True and clean["checks"] == legs
        assert clean["paired_raw"] == [500000, 496250, 492529]
        for index, side in enumerate(legs):
            for choice in ("A", "B"):
                changed = []

                def replace(stage, body, alternate):
                    if stage != side:
                        return None
                    changed.append(stage)
                    other = alternate(point=choice)
                    assert other is not body and all(other[k] == body[k] for k in fields)
                    return other

                result = run(program=program, edit=replace)
                assert changed == [side] and result["source"] == "inert"
                assert result["authority"] is False and result["synthetic"] is True
                if choice == "A":
                    assert result == clean
                    controls += 1
                else:
                    assert result["reason"] == side + " unsupported or inconsistent route preview"
                    assert result["checks"] == legs[:index+1]
                    assert result["observed_inputs"] == clean["observed_inputs"][:index+1]
                    assert result["sent"] == clean["sent"][:index+1]
                    assert result["decoded"] == clean["decoded"][:index]
                    assert result["full"] is False and result["paired_raw"] == [None] * 3
                    held += 1
    assert (controls, held) == (4, 4)
    return dict(baseline_pairs=2, same_point_controls=controls, mismatched_point_rejections=held,
                compared_public_fields=len(fields), synthetic_runs=10, extra_requests=0,
                stale_pairs_retained=0, synthetic_only=True)
