"""First-page binding tests and synthetic-only twelve-slot controls."""
from hashlib import sha256
from pathlib import Path
import runpy
import unittest


ROOT = Path(__file__).resolve().parent
api = runpy.run_path(str(ROOT/"boundary.py"))
binding, slots, window = (api[k] for k in ("check_binding","check_slots","check_window"))
saved = (ROOT.parent/"first/PriceChecks.html").read_bytes()
page = saved.decode("utf-8")
synthetic = {
    "pass":4, "later":4, "reports":18, "candidates":20, "requested":8, "skipped":12,
    "failed":3, "pairs":5, "approved":0, "vetoed":19, "full_worker_slots":11,
    "stale":1, "outage":2,
}
expected = {"pass":"4/12","later":"4/11","reports":"18/20","checked":"8/20","skipped":"12",
            "failed":"3","pairs":"5","approved":"0","vetoed":"19","workers":"11/12",
            "stale":"1","outage":"2"}
pieces = [f'<b data-window="{k}">{v}</b>' for k,v in expected.items()]
combined = page.replace("</main>","".join(pieces)+"</main>")


class Boundary(unittest.TestCase):
    def test_saved_page(self):
        self.assertEqual(sha256(saved).hexdigest(),"5dbc38661a01d784b13da8f302b5c0ef26a47c107ca77ac6f677b1efa9d0b4c9")
        self.assertTrue(binding(page))

    def test_caption_only_changes(self):
        for a,b in (("Published","Observed"),("Workers","Approved"),
                    ("Failed checks","Vetoed"),("RugCheck reports","Candidates checked")):
            changed=page.replace(a,"{tmp}").replace(b,a).replace("{tmp}",b)
            self.assertTrue(api["first"]["check"](changed))
            self.assertRaises(ValueError,binding,changed)
        self.assertRaises(ValueError,binding,page.replace('datetime="2026-12-30"','datetime="2026-12-29"'))

    def test_reordered_tags_and_values(self):
        a='<span data-first="approved">0</span>'
        b='<span data-first="failed">0</span>'
        changed=page.replace(a,"{tmp}").replace(b,a).replace("{tmp}",b)
        self.assertTrue(api["first"]["check"](changed))
        self.assertRaises(ValueError,binding,changed)
        changed=page.replace('<div><dt>Skipped</dt><dd><span data-first="skipped">3</span></dd></div>',
                             '<div><dd><span data-first="skipped">3</span></dd><dt>Skipped</dt></div>')
        self.assertRaises(ValueError,binding,changed)

    def test_slot_chronology(self):
        c=list(range(17738,17750))
        self.assertTrue(slots(c))
        self.assertTrue(slots([17738]+[None]*11))
        for bad in (c+[c[0]],c[1:],[None]+c[1:],[17738.0]+c[1:],[True]+c[1:],
                    c[:4]+[c[0]]+c[5:], c[:3]+[c[4],c[3]]+c[5:]):
            self.assertRaises(ValueError,slots,bad)

    def test_window_fields(self):
        self.assertTrue(binding(combined))
        self.assertTrue(window(combined,synthetic))
        self.assertRaises(ValueError,window,page,synthetic)
        for part in pieces:
            for forged in ("",part+part,part.replace('">','">9',1),"<template>"+part+"</template>"):
                self.assertRaises(ValueError,window,combined.replace(part,forged),synthetic)
        for original,wrong in (("4/12","4/11"),("4/11","4/12"),("8/20","5/20"),("11/12","11/11")):
            self.assertRaises(ValueError,window,combined.replace(original,wrong),synthetic)

    def test_rejected_totals(self):
        for key in synthetic:
            for value in (True,False,1.0,None,"0",-1):
                self.assertRaises(ValueError,window,combined,synthetic|{key:value})
        for invalid in ({"later":5},{"pass":12},{"requested":9},{"pairs":4},{"full_worker_slots":13},
                        {"reports":21},{"unexpected":1}):
            self.assertRaises(ValueError,api["window_labels"],synthetic|invalid)


if __name__=="__main__":
    unittest.main()
