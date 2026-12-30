"""Read-only first receipt checks and altered local copies. No page file is required."""
from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import runpy
import unittest


api = runpy.run_path(str(Path(__file__).with_name("first.py")))
check, validate = api["check"], api["validate"]
expected = {
    "cycle":"17738", "date":"30 Dec 2026", "published":"03:06:30.540 UTC",
    "observed":"03:06:30.654 UTC", "reports":"3/3", "checked":"0/3", "pairs":"0",
    "skipped":"3", "failed":"0", "vetoed":"3", "approved":"0", "workers":"12",
    "votes":"12 · 12 · 12",
}


def field(key,value):
    return f'<b data-first="{key}">{value}</b>'


tags = [field(k,v) for k,v in expected.items()]
page = ('<!doctype html><html><head><title>Example</title></head><body>'
        '<header>'+''.join(tags[:4])+'</header><article id="first-scan">'+''.join(tags[4:8])+
        '</article><section id="first-evidence">'+''.join(tags[8:])+'</section></body></html>')


class FirstContract(unittest.TestCase):
    def test_real_receipt_and_visible_values(self):
        self.assertTrue(validate(api["receipt"]()))
        self.assertTrue(validate(json.loads(api["FIRST"].read_bytes())))
        self.assertEqual(api["labels"](),expected)
        self.assertTrue(check(page))
        self.assertTrue(check(page.replace("·","&middot;")))

    def test_missing_aggregate_and_empty_are_not_zero(self):
        original = api["receipt"]()
        for bad in (None,{},[],original | {"counts":None},original | {"counts":{}},
                    {k:v for k,v in original.items() if k!="counts"}):
            self.assertRaises(ValueError,validate,bad)
        self.assertEqual(expected["checked"],"0/3")
        self.assertRaises(ValueError,check,page.replace("0/3","0/0"))
        self.assertRaises(ValueError,check,page.replace('data-first="approved">0','data-first="approved">'))

    def test_reject_altered_counts_and_boolean_substitution(self):
        original = api["receipt"]()
        for key in ("approved","cycle","vetoed","skipped","failed"):
            for bad in (False, str(original[key]), float(original[key]), original[key]+1):
                self.assertRaises(ValueError,validate,original | {key:bad})
        for key,value in original["counts"].items():
            bad = deepcopy(original)
            bad["counts"][key] = 0 if type(value) is bool else value+1
            self.assertRaises(ValueError,validate,bad)
        for bad in (original | {"extra":0},original | {"vote_counts":[12,12,True]},
                    original | {"vote_counts":[12,12,12.0]},original | {"vote_counts":[12,12]}):
            self.assertRaises(ValueError,validate,bad)

    def test_submillisecond_edit_and_both_clocks(self):
        original = api["receipt"]()
        for key in ("published","at"):
            altered = original[key] + Decimal("0.0000001")
            self.assertEqual(api["milliseconds"](altered),api["milliseconds"](original[key]))
            self.assertRaises(ValueError,validate,original | {key:altered})
        for old,new in ((".540",".541"),(".654",".653"),(" UTC",""),("30 Dec","31 Dec")):
            self.assertRaises(ValueError,check,page.replace(old,new,1))

    def test_each_label_is_required_exactly_once(self):
        for key,value in expected.items():
            tag=field(key,value)
            for replacement in ("",tag+tag,field(key,value+"0"),f"<!-- {tag} -->",f"<script>{tag}</script>",
                                f"<div hidden>{tag}</div>",f'<div aria-hidden="true">{tag}</div>',
                                f'<div style="display: none">{tag}</div>'):
                self.assertRaises(ValueError,check,page.replace(tag,replacement,1))
        self.assertRaises(ValueError,check,page+field("extra",0))
        self.assertRaises(ValueError,check,page.replace('data-first="cycle"','data-first="cycle" data-first="cycle"'))
        self.assertRaises(ValueError,check,page.replace(">17738<","><span>17738</span><"))


if __name__ == "__main__":
    unittest.main()
