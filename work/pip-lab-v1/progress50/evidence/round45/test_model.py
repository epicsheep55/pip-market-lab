"""Read-only publication checks for the frozen reviewed edition."""
from copy import deepcopy
from pathlib import Path
from runpy import run_path
import unittest

F=run_path(str(Path(__file__).with_name("model.py")))


class Publication(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.payload,cls.page,cls.pins=F["load_publication"]()

    def test_published_bytes(self):
        result=F["proof"](self.payload,self.page)["result"]
        self.assertEqual(result["page_sha256"], F["SOURCES"][F["PAGE"]])
        self.assertEqual(result["model_sha256"], "9d58be8aaed0d0b12df7604e78171de75ffd3f576784f76703c19f5e8f14d45d")
        self.assertEqual(result["bytes"],54367)

    def test_no_replaced_bindings(self):
        for src in ("",'const model={"x":false,"x":true};\n','const model={"x":NaN};\n',
                    'const model=[];\n', 'const model={"x":true};\nconst model={};\n'):
            self.assertRaises(ValueError,F["extract"],"<script>"+src+"</script>")

    def test_claim_tampering(self):
        for location in ("cash","control","no_best","no_month","no_asset","sales"):
            copy=deepcopy(self.payload)
            copy["history"]["0"]["full"]["counts"][location]+=1
            self.assertRaises(ValueError,F["proof"],copy,self.page)
        copy=deepcopy(self.payload)
        copy["steps"][3]["gone"]=1
        self.assertRaises(ValueError,F["proof"],copy,self.page)

    def test_no_page_side_effects(self):
        self.assertIn("default-src 'none'",self.page)
        self.assertEqual(self.page.count("<script"),1)
        for unsafe in ("fetch(","XMLHttpRequest","localStorage","navigator.sendBeacon","new WebSocket("):
            self.assertNotIn(unsafe,self.page)

    def test_count_the_right_slice(self):
        for w in ("full","restart"):
            allcases=self.payload["history"]["0"][w]
            self.assertEqual(allcases["cases"],36)
            self.assertEqual(allcases["daily_cases"],32)
            allrules=[h[w] for key,h in self.payload["history"].items() if key!="0"]
            self.assertEqual(len(allrules),9)
            for key,number in allcases["counts"].items():
                self.assertEqual(number,sum(row["counts"].get(key,0) for row in allrules))
                self.assertLessEqual(number,18 if key=="extra" else 32 if key=="control" else 36)


if __name__=="__main__":
    unittest.main()
