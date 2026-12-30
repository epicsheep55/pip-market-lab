"""Public decision memory presents hints only. No account or network access."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from core.models import MAX_AGE
from data.feeds import _rotate
from data.review_memory import remember, load_history
from tests.test_scout_review import T, coin, refusal


def warning(t=T, **fields):
    inputs = dict(creator="creator", dev_status="adverse observation on a prior mint",
                  dev_dumps=1, dev_rugs=None, dev_at=None, dev_prior_launches=None)
    c = coin(t=t, **(inputs | fields))
    row = refusal(c, t, "other")
    row["reference_only"] = False
    for ballot in row["votes"]:
        if ballot["agent"] == "RUG_GUARD":
            ballot["vote"] = "NO"
    row["vetoes"].insert(0, "RUG_GUARD")
    row["yes"] -= 1
    row["dev_status"] = "Adverse creator activity · sale flag on a prior launch"
    row["sniper_trigger"] = "Entry trigger met"
    return row


def hint(*rows):
    history = {}
    for row in rows:
        remember(history, row, row["at"])
    return history.get(KEY)


def lead(t=T+30, **fields):
    return coin(t=t, **(dict(audit_at=None, creator="", volume_5m=60000, price=3.) | fields))


KEY = coin().mint, coin().pair


class AdverseRotation(TestCase):
    def test_creator_warning_still_matters_during_price_jump(self):
        r = warning()
        old = deepcopy(r)
        for name in ("", "creator"):
            self.assertEqual(hint(r).penalty(lead(creator=name), T+30), 2)
        self.assertEqual(r, old)

    def test_uses_original_audit_age_even_if_rediscovered(self):
        first = warning()
        again = warning(T+60, audit_at=T)
        h = hint(first, again)
        self.assertEqual(h.penalty(lead(T+MAX_AGE), T+MAX_AGE), 2)
        self.assertEqual(h.penalty(lead(T+MAX_AGE+1), T+MAX_AGE+1), 0)

    def test_new_issuer_and_fresh_audit_reopen_inspection(self):
        h = hint(warning())
        for update in (dict(creator="other"), dict(audit_at=T+1), dict(quote_mint="other"),
                       dict(dex_id="other"), dict(observed_at=T-1), dict(source="mock"),
                       dict(audit_at=True), dict(observed_at=T+31)):
            self.assertEqual(h.penalty(lead(**update), T+30), 0, update)

    def test_actual_adverse_counts_required(self):
        for change in (dict(dev_dumps=0), dict(dev_dumps=None), dict(dev_dumps=True),
                       dict(dev_dumps=-1), dict(dev_status="creator signature check pending"),
                       dict(creator=""), dict(creator="  "), dict(creator=123),
                       dict(audit_at=T-MAX_AGE-1), dict(audit_at=None), dict(audit_at=T+1)):
            h = hint(warning(**change))
            self.assertTrue(h is None or h.reason != "creator veto", change)

    def test_prior_rug_flag_without_a_sale(self):
        h = hint(warning(dev_dumps=None, dev_rugs=1))
        self.assertEqual(h.penalty(lead(), T+30), 2)

    def test_current_mint_sales_can_expire_before_the_audit(self):
        h = hint(warning(dev_status="recent adverse observation on this mint"))
        self.assertNotEqual(h.reason, "creator veto")
        self.assertEqual(h.penalty(lead(), T+30), 0)

    def test_faults_reference_and_false_veto_do_not_change_timing(self):
        for update in (dict(reference_only=True), dict(faults=["bad"]), dict(vetoes=[]),
                       dict(approved=True), dict(entered=True), dict(event="hold"),
                       dict(votes=[]), dict(yes=12)):
            h = hint(warning() | update)
            self.assertTrue(h is None or h.reason != "creator veto", update)

    def test_recovery_clears_veto_and_restart_keeps_bound(self):
        old = warning()
        fresh = warning(T+30, dev_dumps=0)
        self.assertNotEqual(hint(old, fresh).reason, "creator veto")
        with TemporaryDirectory() as directory:
            log = Path(directory) / "decisions.jsonl"
            log.write_text(json.dumps(old)+"\n", encoding="utf-8")
            h = load_history(log,T+30)[KEY]
            self.assertEqual(h.penalty(lead(), T+30), 2)
            self.assertEqual(h.penalty(lead(T+121),T+121), 0)

    def test_other_leads_get_a_slot_and_real_rechecks_keep_their_place(self):
        queue = [lead()] + [coin(i, t=T+30) for i in range(1,5)]
        history = {KEY:hint(warning())}
        keep, skipped = _rotate(queue,3,history,(),T+30,funded_search=True)
        self.assertEqual(skipped,1)
        self.assertNotIn(queue[0],keep)
        self.assertIn(queue[0],_rotate(queue,3,history,(KEY,),T+30,funded_search=True)[0])
        self.assertEqual(_rotate(queue[:1],3,history,(),T+30,funded_search=True),(queue[:1],0))
        self.assertEqual(_rotate([replace(queue[0],pair="other"),*queue[1:]],3,history,(),
                                 T+30,funded_search=True)[1],0)
