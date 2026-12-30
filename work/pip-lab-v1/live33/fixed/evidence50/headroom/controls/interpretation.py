"""Fictional completed lists only. Eligibility and opportunity flags are given, never chosen."""


def proof():
    checks = 0

    def check(ok):
        nonlocal checks
        if not ok:
            raise ValueError("fictional comparison changed")
        checks += 1

    # Each tuple is one ordered 30-second position. Only the last place may differ
    # in these examples. A and B stand for the retained leader and protected name.
    # The last field counts a known opportunity before any branch decision.
    same = ("complete", "ABC", "ABC", 0)
    early = ("complete", "ABC", "ABD", 1)
    catches_up = ("complete", "ABD", "ABD", 0)
    later = ("complete", "ABC", "ABE", 1)
    empty = ("empty", "", "", 0)
    partial = ("partial", "AB", "AB", None)
    unresolved = ("unresolved", None, None, None)

    def count(rows):
        check(0 < len(rows) <= 12)
        exposure = {k: sum(row[0] == k for row in rows)
                    for k in ("complete", "empty", "partial", "unresolved")}
        check(sum(exposure.values()) == len(rows))
        end = next((i for i, row in enumerate(rows) if row[0] in ("partial", "unresolved")), len(rows))
        original, branch, introduced = set(), set(), set()
        opportunities = 0
        for _, left, right, available in rows[:end]:
            opportunities += available
            if left != right:
                check(available == 1 and left[:-1] == right[:-1])
                check(left[-1] in original and right[-1] not in branch.union(left))
                introduced.add(right[-1])
            original.update(left)
            branch.update(right)
            check(original <= branch)
        gross = len(introduced)
        pulled = len(introduced & original)
        gain = len(branch) - len(original)
        check(gross <= opportunities and gain == gross - pulled)
        return dict(positions=len(rows), exposure=exposure, complete_prefix=end,
                    partial_known_rows=sum(len(r[1]) for r in rows if r[0] == "partial"),
                    missing_positions=sum(r[1] is None for r in rows),
                    excluded_suffix=len(rows)-end, unknown_opportunities=sum(r[3] is None for r in rows),
                    prefix_opportunities=opportunities, gross=gross, pulled_forward=pulled,
                    original_unique=len(original), branch_unique=len(branch), final_gain=gain,
                    retained_per_opportunity=[gain, opportunities] if opportunities else None,
                    proposed_two_extra_test=(gain >= 2) if end == 12 else None)

    tied = count([same, early, empty, catches_up])
    check((tied["gross"], tied["pulled_forward"], tied["final_gain"]) == (1, 1, 0))
    check(tied["original_unique"] == tied["branch_unique"] == 4)
    two = count([same, early, empty, catches_up, later])
    one = count([same, same, empty, catches_up, later])
    check(two["final_gain"] == one["final_gain"] == 1)
    check(two["retained_per_opportunity"] == [1, 2] and one["retained_per_opportunity"] == [1, 1])
    check(count([same, empty])["retained_per_opportunity"] is None)

    gap = count([same, early, empty, partial, unresolved, catches_up])
    check(gap["complete_prefix"] == 3 and gap["excluded_suffix"] == 3)
    check(gap["exposure"] == dict(complete=3, empty=1, partial=1, unresolved=1))
    check(gap["partial_known_rows"] == 2 and gap["missing_positions"] == 1)
    check(gap["final_gain"] == 1 and gap["unknown_opportunities"] == 2)
    check(count([same, early, empty, unresolved, catches_up])["complete_prefix"] == 3)
    # The exact same first three screens can finish tied or ahead on a fourth.
    check(count([same, early, empty, same])["final_gain"] == 1 and tied["final_gain"] == 0)
    prefix = [same, early, empty, later]
    complete = count(prefix + [same]*8)
    faded = count(prefix + [catches_up] + [same]*7)
    incomplete = count(prefix + [partial] + [same]*7)
    check(complete["proposed_two_extra_test"] is True and complete["final_gain"] == 2)
    check(faded["proposed_two_extra_test"] is False and faded["gross"] == 2)
    check(incomplete["proposed_two_extra_test"] is None and incomplete["final_gain"] == 2)
    return dict(checks=checks, early_only=tied, two_opportunities=two, one_opportunity=one,
                interrupted=gap,
                retrospective_proposal="Two net extra names at twelve complete positions only. "
                                       "Two early names can leave one, and a partial interrupts the test "
                                       "even when the descriptive prefix has two extra names.",
                decision="Count distinct names on the same uninterrupted complete prefix. "
                         "Keep known empty positions and report incomplete exposure separately.",
                disproof="One early addition can leave zero extra names. Two opportunities and "
                         "one opportunity can both finish with one extra name.",
                limits="The split assumes a shared original list and only repeated names displaced. "
                       "A prefix advantage need not survive another screen. Counts describe these "
                       "fictional lists only and do not establish causal effects or eligibility.")
