"""Synthetic interpretation of the registered observed-list comparison. No ranking."""

SOURCES = {"operator/coverage/Hypothesis.md":
           "e1f0b8b51d725f7b5c0f0b674c82d0c6dee04fcc0b72b2d51ebd777eb3527eeb"}


def proof():
    checks = 0
    def check(ok):
        nonlocal checks
        if not ok:
            raise ValueError("observed-list example changed")
        checks += 1

    def count(positions):
        check(len(positions) == 12)
        known = [p for p in positions if p["rows"] is not None]
        check(positions[:len(known)] == known)
        original, overlay, added = set(), set(), {}
        sources = ("complete", "partial")
        for i, p in enumerate(known, 1):
            left, right = p["rows"]
            check(p["source"] in sources and len(left) == len(right) == 3)
            if left != right:
                check(left[:2] == right[:2] and left[-1] in original)
                candidate = right[-1]
                check(candidate not in overlay.union(left))
                added[candidate] = (i, p["source"])
            original.update(left)
            overlay.update(right)
        # A later original, even on an intact partial list, cancels an early addition.
        retained = {name: origin for name, origin in added.items() if name not in original}
        check(set(retained) == overlay - original)
        net = len(overlay) - len(original)
        intact = len(known) == 12
        enough = len({i for i, _ in retained.values()}) >= 2 and net >= 2
        return dict(by_source={s: dict(screens=sum(p["source"] == s for p in known),
                    gross=sum(kind == s for _, kind in added.values()),
                    remaining_at_known_end=[i for i, kind in retained.values() if kind == s])
                    for s in sources},
                    unresolved=12-len(known), known_net=net, final_net=net if intact else None,
                    passes=intact and enough and not (original - overlay))

    def row(source, left="ABC", right="ABC"):
        return dict(source=source, rows=(left, right))
    # Original eventually includes D on a complete screen and E on a partial one.
    trial = [row("complete"), row("partial", right="ABD"), row("complete", right="ABE"),
             row("complete", right="ABF"), row("complete", "ABD", "ABD"),
             row("partial", "ABE", "ABE"), row("partial", right="ABG")]
    full = count(trial + [row("complete") for _ in range(5)])
    check(full["passes"] and full["final_net"] == 2)
    check(full["by_source"]["complete"] == dict(screens=9, gross=2, remaining_at_known_end=[4]))
    check(full["by_source"]["partial"] == dict(screens=3, gross=2, remaining_at_known_end=[7]))
    caught = count(trial + [row("complete") for _ in range(4)] + [row("complete", "ABG", "ABG")])
    check(caught["final_net"] == 1 and not caught["passes"])
    interrupted = count(trial + [dict(rows=None) for _ in range(5)])
    check(interrupted["known_net"] == 2 and interrupted["unresolved"] == 5)
    check(interrupted["final_net"] is None and not interrupted["passes"])
    return dict(checks=checks, intact=full, interrupted=interrupted,
                decision="Intact partial lists count. Four early additions leave two after all later "
                         "original names are removed, one from each source class.",
                disproof="A later original can reduce the final gain to one. Five missing positions "
                         "leave two provisional additions and no full result.",
                limits="Fictional ordered choices assume all protections and no extra calls. "
                       "Attribution is conditional on observed lists and cannot establish market-wide coverage.")
