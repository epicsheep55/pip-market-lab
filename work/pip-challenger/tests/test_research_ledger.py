"""The one vote change must not make duplicate demand into extra votes."""
import csv
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from core.models import AGENTS
from research.ledger import export,substitute


class ComparisonTable(unittest.TestCase):
    def test_frozen_schema_matches_the_scanner(self):
        from research import schema
        from core.models import APPROVALS,VETOES
        from live.tokens import TOKEN_2022
        self.assertEqual((AGENTS,APPROVALS,VETOES,TOKEN_2022),
                         (schema.AGENTS,schema.APPROVALS,schema.VETOES,schema.TOKEN_2022))

    def test_only_one_slot_per_research_vote(self):
        no_x=list(set(AGENTS)-{'X_SENTIMENT'})
        for state in (None,False,True,"unknown",1):
            with self.subTest(state=state):
                expected=11+int(state is True)
                self.assertEqual(substitute(list(AGENTS),state),expected)
                self.assertEqual(substitute(no_x,state),expected)

    def test_export_preserves_missing_fields_without_overwriting(self):
        with TemporaryDirectory()as temp,patch("research.ledger.audit",return_value=[dict(token="TEST",minimum=None)]):
            f=Path(temp)/"reviews.csv"
            self.assertEqual(export(Path(temp),f),1)
            with f.open(encoding="utf-8-sig")as stream:
                self.assertEqual(list(csv.DictReader(stream)),[{"token":"TEST","minimum":""}])
            with self.assertRaises(FileExistsError):
                export(Path(temp),f)
            with self.assertRaises(ValueError):
                export(Path(temp),f.with_suffix('.py'))
