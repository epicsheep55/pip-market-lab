"""Exercise every complete ballot and cross-check the static demo with the Python engine."""
from itertools import product
import json
from pathlib import Path
import sys
from unittest import TestCase, main


ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "outputs" / "crypto_consensus"))

from core.models import AGENTS, ROLE_NAMES, VETOES
from core.voting_engine import tally


REQUIRED = frozenset(("RUG_GUARD", "MACRO_CHIEF"))


def ballot(yes):
    return [
        {
            "agent": agent,
            "vote": "YES" if agent in yes else "NO",
            "confidence": 100,
            "reason": "Fictional input for a complete tally",
        }
        for agent in AGENTS
    ]


def config(key):
    # Read the three JSON literals without evaluating JavaScript or starting a browser.
    script = (ROOT / "demo" / "demo.js").read_text(encoding="utf-8")
    value = script.split(f"const {key} = ", 1)[1]
    data, end = json.JSONDecoder().raw_decode(value)
    if not value[end:].startswith(";"):
        raise ValueError(f"Expected a JSON literal for {key}")
    return data


class DecisionChecks(TestCase):
    def test_every_complete_ballot(self):
        self.assertEqual(len(set(AGENTS)), 12)
        self.assertEqual(VETOES, REQUIRED)
        passed = blocked_by_veto = 0
        for bits in product((False, True), repeat=12):
            supporters = {name for name, supports in zip(AGENTS, bits) if supports}
            decision = tally(ballot(supporters))
            self.assertEqual(decision.yes, len(supporters))
            self.assertSetEqual(set(decision.vetoes), REQUIRED - supporters)
            self.assertEqual(
                decision.approved, len(supporters) >= 10 and REQUIRED <= supporters
            )
            passed += int(decision.approved)
            blocked_by_veto += int(len(supporters) >= 10 and not decision.approved)
        self.assertEqual((passed, blocked_by_veto), (56, 23))
        print("4,096 complete ballots checked. 56 passed. Vetoes blocked 23 with 10+ yes votes.")

    def test_one_bad_ballot_blocks_even_eleven_yes_votes(self):
        votes = ballot(set(AGENTS))
        invalid = (
            votes[1:],
            votes + [votes[0]],
            [dict(votes[0], confidence=True)] + votes[1:],
            [dict(votes[0], agent="UNREGISTERED")] + votes[1:],
        )
        for case in invalid:
            self.assertFalse(tally(case).approved)
        self.assertFalse(tally(votes, faults=("worker timeout",)).approved)

    def test_walkthrough_matches_core_tally(self):
        self.assertEqual([row[0] for row in config("agents")], list(ROLE_NAMES.values()))
        self.assertEqual({AGENTS[i] for i in config("mandatory")}, REQUIRED)
        actual = []
        for dissent in config("scenarios"):
            support = {name for i, name in enumerate(AGENTS) if i not in dissent}
            result = tally(ballot(support))
            actual.append((result.yes, result.approved, result.vetoes))
        self.assertEqual(actual, [
            (11, False, ("RUG_GUARD",)),
            (11, False, ("MACRO_CHIEF",)),
            (9, False, ()),
            (10, True, ()),
        ])


if __name__ == "__main__":
    main(verbosity=2)
