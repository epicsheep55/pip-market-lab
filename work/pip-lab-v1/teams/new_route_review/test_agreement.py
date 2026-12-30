"""End-to-end release-file tests on temporary synthetic records, with no service imports."""
import csv
import io
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import agreement as a
import fixture_export
import reader as r
import test_reader as t

CHECKED = "2016fc0a411d15e54db95bcf2caa213a1671ddc071c13515f5ccf3d0bc5dcb11"


class Release(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cases = json.loads(a.pinned(r.STUDY/"fixtures"/"Checked.json", CHECKED))

    def stage(self, name, defect=None):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            base = Path(folder)
            source, pin, receipts = t.fixture(base, **fixture_export.scenarios()[name])
            private_copy = base/"independent"
            private_copy.mkdir()
            for f in (*a.frozen()["code"], "Preflight.json"):
                (private_copy/f).write_bytes((HERE/f).read_bytes())
            report = r.read_report(source,pin,receipts,t.FINISH)
            report["reader"] = {f:r.sha((private_copy/f).read_bytes()) for f in ("reader.py","arithmetic.py")}
            if defect=="report":
                report["results"]["primary"]["cash_sum"] += 1
            independent = t.write(private_copy/"Verified-day.json",report)
            totals, rows = t.deepcopy(self.cases[name])
            if defect=="retimed":
                rows[0]["sale_to_sale_ms"] += 1
            if defect=="unexpected_asset":
                rows[0]["asset"]="OTHER"
            if defect=="missing_row":
                rows.pop()
            if defect=="bool_for_int":
                totals["choices"][a.KEY]["schedule"][0] = True
            if defect=="economic":
                totals["choices"][a.KEY]["uniform_x3"]["total"] += 1
            raw = io.StringIO(newline="")
            table = csv.DictWriter(raw, fieldnames=list(rows[0])[::-1],lineterminator="\n")
            table.writeheader()
            table.writerows(rows)
            body = raw.getvalue().encode("utf8")
            (source/"Final-22.csv").write_bytes(body)
            totals.update(pin=pin,hashes=receipts,rows=r.sha(body))
            official = t.write(source/"Final-22.json",totals)
            # A simulated clock is scoped to the temporary test files above.
            epoch = t.FINISH if defect!="early" else t.START+21*r.HOUR+200_000
            with patch.object(a,"HERE",private_copy), patch.object(r,"STUDY",source), \
                 patch.object(a,"time",SimpleNamespace(time_ns=lambda:epoch*1_000_000)):
                return a.released(official,independent)

    def test_complete(self):
        self.assertEqual(self.stage("complete")["checks"],
                         dict(rows=656,fields_per_row=32,coverage_groups=60,choice_profiles=48,
                              primary="positive_one_day",sent=580))

    def test_gaps(self):
        self.assertEqual(self.stage("missed")["checks"]["primary"],"incomplete")

    def test_stop(self):
        self.assertEqual(self.stage("refusal")["checks"]["sent"],16)

    def test_bad_report(self):
        with self.assertRaisesRegex(r.Refused,"recomputed evidence mismatch"):
            self.stage("complete","report")

    def test_unclosed_last_window(self):
        with self.assertRaisesRegex(r.Refused,"window still open"):
            self.stage("complete","early")

    def test_altered_csv(self):
        for defect in ("retimed","unexpected_asset","missing_row"):
            with self.subTest(defect=defect), self.assertRaisesRegex(r.Refused,"CSV"):
                self.stage("complete",defect)

    def test_altered_economics_or_types(self):
        for defect in ("bool_for_int","economic"):
            with self.subTest(defect=defect), self.assertRaisesRegex(r.Refused,"final.choices"):
                self.stage("complete",defect)


if __name__=="__main__":
    r.require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
              and __debug__ and sys.version_info[:2]==(3,12), "use Python 3.12 -B -I -S")
    unittest.main()
