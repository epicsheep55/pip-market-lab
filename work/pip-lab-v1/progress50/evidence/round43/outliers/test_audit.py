"""Independent grouped counts and synthetic boundary examples for the projection."""
from collections import Counter
from decimal import Decimal as D
import json
from pathlib import Path
from runpy import run_path
import unittest

audit = run_path(str(Path(__file__).with_name("audit.py")))


def example(i, **changes):
    return dict(dict(i=i,asset=1,pool=2,principal=500000,at=120,migration_at=30,
                     dex=True,confirmed=True,covered=True,same_mint=True,same_pool=True,
                     source=True,migration=True,rug=True,macro=True,quote=True,veto=False),
                **changes)


class Rechecks(unittest.TestCase):
    def test_saved_counts(self):
        result = audit["proof"]()
        expected = {
            "all":[(179,43,55,124),(144,18,27,117),(37,10,14,23),(1,1,1,0),(0,0,0,0)],
            "exact50":[(105,30,30,75),(82,14,14,68),(18,8,8,10),(1,1,1,0),(0,0,0,0)]}
        fields = ("rows","pools","variants","repeats")
        stages = ("all","market","preliminary","usable","qualifies")
        self.assertEqual(result, {g:{s:dict(zip(fields,c,strict=True)) for s,c in zip(stages,counts,strict=True)}
                                  for g,counts in expected.items()})

    def test_independent_frequency_counts(self):
        result = audit["proof"]()
        rows = json.loads((audit["ROOT"]/audit["PATH"]).read_bytes(),parse_float=D)
        for group in result:
            subset = [r for r in rows if group=="all" or r["principal"]==500000]
            for stage,predicate in (
                ("all",lambda r: True),
                ("market",lambda r: r["dex"] and r["covered"] and r["source"] and r["confirmed"]
                    and r["same_pool"] and r["same_mint"] and r["asset"]!=r["pool"]
                    and r["migration_at"] is not None and r["at"]-90<=r["migration_at"]<=r["at"]),
                ("preliminary",lambda r: r["migration"] and r["rug"]),
                ("usable",lambda r: r["quote"]),
                ("qualifies",lambda r:r["macro"] and not r["veto"])):
                subset = list(filter(predicate,subset))
                counts = Counter((r["asset"],r["pool"],r["principal"]) for r in subset)
                self.assertEqual(result[group][stage],dict(rows=len(subset),
                    pools=len({key[:2] for key in counts}), variants=len(counts),
                    repeats=sum(n-1 for n in counts.values())))

    def test_repeats_reset_after_filtering(self):
        totals = audit["_count"]([example(0,rug=False),example(1),example(2,principal=750000),
                                  example(3),example(4,asset=3,pool=4)])
        self.assertEqual(totals["all"]["all"],dict(rows=5,pools=2,variants=3,repeats=2))
        self.assertEqual(totals["all"]["preliminary"],dict(rows=4,pools=2,variants=3,repeats=1))
        self.assertEqual(totals["exact50"]["qualifies"],dict(rows=3,pools=2,variants=2,repeats=1))

    def test_boundaries_and_required_approval(self):
        rows = [example(0),example(1,migration_at=D("29.999")),example(2,migration_at=121),
                example(3,migration_at=None),example(4,migration=False),example(5,macro=False),
                example(6,veto=True),example(7,quote=False),example(8,pool=1)]
        result = audit["_count"](rows)["all"]
        self.assertEqual([r["rows"] for r in result.values()],[9,5,4,3,1])

    def test_bad_observations_stop(self):
        for row in (example(1),example(0,quote=1),example(0,asset=True),example(0,at=False)):
            with self.assertRaises(ValueError):
                audit["_count"]([row])


if __name__ == "__main__":
    unittest.main()
