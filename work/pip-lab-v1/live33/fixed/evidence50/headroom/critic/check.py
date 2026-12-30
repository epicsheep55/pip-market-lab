"""Three-screen fictional witnesses. No ranking, matching engine or selector."""


def proof():
    # Each letter is the third slot. Every screen also has the same fixed
    # leader L and protected P. R, X and Y are ordinary equal-flow coins.
    def gain(baseline, branch):
        return len(set(branch) - set(baseline)) - len(set(baseline) - set(branch))

    # Two eligible screens have only one distinct outsider between them.
    shared = {(2, "X"), (3, "X")}
    # X at screen 2 is already in the eventual baseline at screen 3.
    later = {(2, "X")}
    fixed_edges = {(i, x) for i, x in later if x not in "RRX"}
    examples = {
        "shared_outsider": dict(legal_screens=len(shared), frozen_matching=1,
                               gain=gain("RRR", "RXR")),
        # An additional option only at screen 2 changes the best witness.
        "greedy_first": dict(options=[["X", "Y"], ["X"]], frozen_matching=2,
                             greedy_gain=gain("RRR", "RXR"), gain=gain("RRR", "RYX")),
        "appears_later": dict(legal_screens=len(later), frozen_matching=len(fixed_edges),
                              gain=gain("RRX", "RXX")),
        "branch_repeat": dict(frozen_matching=len(fixed_edges), gain=gain("RRX", "RXY")),
    }
    # One coin covers both shared edges, and a single edge witnesses 1.
    if {x for _, x in shared} != {"X"} or (2, "X") not in shared:
        raise AssertionError("shared coin bound")
    if fixed_edges or [v["gain"] for v in examples.values()] != [1, 2, 0, 1]:
        raise AssertionError("unexpected distinct count")
    # Only in the adaptive example does the earlier substitution make
    # screen 3 replaceable. This is inadmissible under frozen repeat status.
    if "X" in "RR" or "X" not in "RX" or "Y" in "RRX":
        raise AssertionError("repeat witness")
    return dict(synthetic=True, checks=len(examples), examples=examples,
                decision="A matching bounds net additions if its graph includes every possible first addition outside the common baseline. Each such coin consumes its own screen.",
                disproof="With ordinary slots R,R,X, an early X can make the final X a repeat. Replacing it with Y gains one, although the frozen graph has no outsider edge. This requires branch-dependent repeats.",
                next_test="Keep the frozen original repeat history. For options X or Y then X, the first choice X gives one gain while Y then X gives two. Count distinct feasible additions separately from eligible screens.")
