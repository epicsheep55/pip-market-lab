"""Private disposable original and supplemental studies. No observed receipts."""
from contextlib import contextmanager, redirect_stdout
from datetime import datetime, UTC
from io import StringIO
import json
from pathlib import Path
from random import Random
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import accounts
import reporting
import release
from gate import source, fixtures
from independent import rebuild, deletions
from independent.fixtures import sample
from test_accounts import example


class FixtureTime(datetime):
    @classmethod
    def now(cls, tz):
        return cls(2026,12,29,1,40,tzinfo=UTC)


@contextmanager
def fixture(mode):
    """Replace only fixture pins and the isolated test root in memory."""
    with tempfile.TemporaryDirectory(dir=HERE) as temp:
        root = Path(temp).resolve()
        upstream = root / "broad_catalog"
        staging = root / "catalog_carry"
        upstream.mkdir()
        staging.mkdir()
        head, final, claim, receipt = fixtures.build(upstream,mode)
        for rel in sorted(release.BASE):
            target = staging / rel
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes((HERE/rel).read_bytes())
        path = sys.path[:]
        try:
            with patch.multiple(source,ROOT=upstream,FIRST_CLAIM=claim,FIRST_VISIT=receipt,
                                _now_ms=lambda:fixtures.AFTER), \
                 patch.multiple(release,HERE=staging,datetime=FixtureTime):
                stamp = release.seal()
                yield staging,["final",stamp,head,final]
        finally:
            sys.path[:] = path


class Integration(unittest.TestCase):
    def test_final_and_repeat_are_identical(self):
        with fixture("complete") as (p, args), redirect_stdout(StringIO()) as console:
            with patch.object(source,"load_final",side_effect=AssertionError("premature source read")):
                release.main(["check",args[1]])
            with self.assertRaises(source.Invalid):
                release.main([*args[:3],"0"*64])
            self.assertFalse(any((p/x).exists() for x in release.OUTPUTS))
            release.main(args)
            first = {x:(p/x).read_bytes() for x in release.OUTPUTS}
            receipt = json.loads(first["Receipt.json"])
            self.assertEqual(receipt["source_final"],args[3])
            self.assertEqual(receipt["outputs"],{x:release.digest(b) for x,b in first.items() if x!="Receipt.json"})
            agreement = json.loads(first["Agreement.json"])
            self.assertEqual(agreement["adjacent_checks"],33)
            self.assertEqual(agreement["primary"]["accounts"],30)
            self.assertEqual(agreement["deletion"]["replays"],18)
            results = json.loads(first["Results.json"])
            x = results["summary"]["broad"]["50"]
            self.assertEqual((x["carry"]["sales"],x["reset"]["sales"]),(5,55))
            self.assertEqual(x["carry"]["end"],"3069.154229")
            self.assertNotIn("price_usd", first["Ledger.json"].decode())
            report = first["Report.md"].decode("utf-8")
            self.assertIn(release.ATTR,report)
            self.assertIn("Carry failed to beat cash at either cost.",report)
            self.assertIn("−30.845771",report)
            for link in re.findall(r"\]\(([^)]+)\)",report):
                self.assertTrue(link.startswith("https://www.coinlore.com/") or (p/link).is_file())
            release.main(args)
            self.assertEqual(first,{x:(p/x).read_bytes() for x in release.OUTPUTS})
            self.assertEqual(console.getvalue().count("independent agreement verified"),2)

    def test_full_unknown_result_survives_terminal_halt(self):
        with fixture("halt") as (p, args), redirect_stdout(StringIO()):
            release.main(args)
            data = json.loads((p/"Results.json").read_bytes())
            self.assertEqual(data["summary"]["broad"]["20"]["carry"],
                             dict(state="unknown",slot="0240",end=None,net=None))
            self.assertEqual(data["cash"]["end"],"3100.000000")
            self.assertEqual(data["coverage"]["broad"]["unknown"],5)
            self.assertEqual(data["effects"]["core"]["50"]["deletion"],None)
            self.assertEqual(json.loads((p/"Agreement.json").read_bytes())["deletion"]["blocked"],6)
            self.assertIn("02:40 UTC (unknown)",(p/"Report.md").read_text(encoding="utf-8"))

    def test_changed_seal_method_or_unrecognized_command_stops_before_source(self):
        with fixture("compact") as (p,args), redirect_stdout(StringIO()), \
                patch.object(source,"load_final",side_effect=AssertionError("source touched")):
            for arguments in (["preview",*args[1:]],["final","1"*64,*args[2:]],["final"]):
                with self.assertRaises(ValueError):
                    release.main(arguments)
            with self.assertRaises(ValueError):
                release.seal()
            (p/"accounts.py").write_bytes(b"modified synthetic copy")
            with self.assertRaisesRegex(ValueError,"method changed"):
                release.main(args)
            self.assertFalse(any((p/x).exists() for x in release.OUTPUTS))

    def test_partial_publication_and_no_overwrite(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            p = Path(tmp).resolve()
            release.publish(p,{"first":b"yes"})
            release.publish(p,{"first":b"yes","second":b"ok"})
            with self.assertRaises(ValueError):
                release.publish(p,{"third":b"must not publish","second":b"wrong"})
            self.assertEqual((p/"second").read_bytes(),b"ok")
            self.assertFalse((p/"third").exists())
            with self.assertRaises(ValueError):
                release.safe_path(p,"../arbitrary.txt")

    def test_independent_reporting_fixture(self):
        h = sample()
        s = accounts.study(h)
        review = dict(primary=rebuild.check(h,s["summary"]),deletion=deletions.check_deletions(h,s["effects"]))
        self.assertEqual(review["primary"]["fields_checked"],460)
        self.assertEqual(review["deletion"]["fields_checked"],272)
        rendered = reporting.report(s,review)
        self.assertIn("Removing the strongest name erased the gain at 50 basis points.",rendered)
        self.assertIn("25.611090",rendered)
        self.assertIn("−33.636223",rendered)
        self.assertNotIn("None",rendered)

    def test_randomized_stress_against_two_readers(self):
        rng = Random(286)
        for j in range(40):
            choices = [rng.sample(range(1,11),rng.randint(0,5)) for _ in range(12)]
            prices = {(t,i):rng.randint(1,700) for t in range(12) for i in range(1,11)}
            h = example(choices,prices)
            if j % 6 == 2:
                h["visits"][rng.randrange(12)] = None
            elif j % 6 == 4:
                for t in range(1,12):
                    removed = sorted(set(choices[t-1]) - set(choices[t]))
                    if removed:
                        h["visits"][t]["rows"][removed[0]-1]["slug"]="reassigned"
                        break
            s = accounts.study(h)
            self.assertEqual(rebuild.check(h,s["summary"])["verdict"],"agree")
            self.assertEqual(deletions.check_deletions(h,s["effects"])["verdict"],"agree")


if __name__=="__main__":
    unittest.main(verbosity=2)
