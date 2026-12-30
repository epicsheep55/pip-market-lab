"""Offline selector checks. No DOM, JavaScript or active page access."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import unittest


here = Path(__file__).resolve().parent
audit = run_path(str(here / "audit.py"))


def archive(name, pin):
    content = (here.parent / "archive" / name).read_bytes()
    if sha256(content).hexdigest() != pin:
        raise ValueError("Different static archive")
    return content.decode("utf-8")


class SelectorChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = archive("Roadmap.txt", "648852dd22d3b25ebfc9d33c4d6da84d62b25322daaa54a60e539ff2eb3e9b7f")
        cls.scan = archive("ScanReview.txt", "3fdf098623d9ddf641ecac7f0352efc0eb49a903f0442e688e7adabeaddcae28")
        cls.report = audit["proof"](cls.page, cls.scan)

    def challenge(self, before, after):
        changed = self.page.replace(before, after, 1)
        self.assertNotEqual(changed, self.page)
        self.assertTrue(audit["proof"](changed, self.scan)["issues"])

    def test_initial_state(self):
        self.assertEqual(self.report["issues"], [])
        self.assertEqual(self.report["result"]["defaults"],
                         dict(feeRule="weak", feeWindow="restart", feeOption="600"))

    def test_all_supported_transitions(self):
        switch = audit["_switch"]
        for value in ("0", "200", "600", "30000"):
            peer = switch("peer", value)
            self.assertEqual(switch("weak", value), value)
            self.assertEqual(peer, value if value in ("0", "200") else "0")
            self.assertEqual(switch("weak", peer), peer)
        self.assertEqual(self.report["result"]["default_round_trip"], ["600", "0", "0"])

    def test_wrong_initial_option(self):
        self.challenge('value="600" selected', 'value="600"')
        self.challenge('value="peer">Four-hour', 'value="peer" selected>Four-hour')

    def test_invalid_fee_must_be_cleared_before_lookup(self):
        self.challenge("Number(opt.value)>200", "Number(opt.value)>=200")
        self.challenge("get('feeOption').value='0';", "")
        self.challenge("peer?model.peer:model.reserved", "peer?model.reserved:model.peer")

    def test_no_hidden_reset_or_stale_outputs(self):
        self.challenge("panel.replaceChildren();", "")
        self.challenge("get('laterRule').hidden=!peer", "get('laterRule').hidden=peer")
        self.challenge("function selectStep(i,move){", "function selectStep(i,move){get('feeWindow').value='full';")
        self.challenge("['feeRule','feeWindow','feeOption']", "['feeRule','feeOption']")

    def test_mobile_labels_and_focus(self):
        self.challenge("<label>Strategy to test<select", "<label><select")
        self.challenge('<p role="status" id="proofText">', '<p id="proofText">')
        self.challenge(":focus-visible{outline:", ":focus-visible{border:")
        self.challenge("#newchecks select{box-sizing:border-box;max-width:100%;", "#newchecks select{")
        self.challenge("minmax(min(100%,170px),1fr)", "minmax(340px,1fr)")

    def test_selector_does_not_cross_pages(self):
        self.assertTrue(audit["proof"](self.page, self.page)["issues"])


if __name__ == "__main__":
    unittest.main()
