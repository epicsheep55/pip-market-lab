"""Only recent, bounded, same-pool raw DEX windows survive a scanner restart."""
from dataclasses import asdict, replace
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from solders.pubkey import Pubkey

from core.models import Candidate
from core.storage import fingerprint
from data.evidence import attach_windows, record_volume
from data.volume_history import _CACHE, _MAX_BYTES, load_windows, save_windows
from data.volume_windows import VolumeWindows

NOW = 1800000000
MINT, PAIR, OTHER = (str(Pubkey.new_unique()) for _ in range(3))


def tick(gap=0,total=750,**changes):
    return replace(Candidate(mint=MINT, symbol="SYN", pair=PAIR, source="live", observed_at=NOW-gap,
                             price=2, age_minutes=100, volume_5m=total), **changes)


def saved(c):
    e = asdict(c)
    return dict(source="live",mode="live",roster="flip12-v1",event="skip",at=c.observed_at + 6,
                evidence=e,mint=c.mint,evidence_hash=fingerprint(e))


class Restart(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.cache = self.folder / _CACHE
        self.ticks = [tick(900,300),tick(600,100),tick(300,200)]
        self.series = VolumeWindows()
        for t in self.ticks:
            self.series.observe(t, t.observed_at)

    def test_raw_medians_survive_no_trade_signal_or_other_pool(self):
        self.assertTrue(save_windows(self.folder,self.series,NOW-120))
        raw = self.cache.read_text()
        for key in ("wallet", "vote", "price", "approval", "quote", "seller", "creator", "volume_median"):
            self.assertNotIn(key,raw)
        recovered = load_windows(self.folder,NOW)
        for other in (tick(pair=OTHER),tick(mint=OTHER),tick(source="mock"),tick(121)):
            self.assertIsNone(recovered.observe(other,NOW)["volume_median_5m"])
        report = recovered.observe(tick(),NOW)
        self.assertEqual(report,self.series.observe(tick(),NOW))
        self.assertEqual((report["volume_windows"],report["volume_median_5m"]),(3,200))

    def test_age_nonoverlap_clock_and_expiry_still_apply(self):
        self.series.observe(tick(299,5000),NOW-299)
        self.assertTrue(save_windows(self.folder,self.series,NOW-1))
        self.assertEqual(load_windows(self.folder,NOW).observe(tick(),NOW)["volume_median_5m"],200)
        self.assertIsNone(load_windows(self.folder,NOW).observe(tick(age_minutes=19),NOW)["volume_median_5m"])
        self.assertFalse(load_windows(self.folder,NOW+3600)._pools)
        self.assertFalse(load_windows(self.folder,NOW-2)._pools)

    def test_same_time_conflict_stays_empty(self):
        self.series.observe(tick(300,999),NOW-300)
        self.assertTrue(save_windows(self.folder,self.series,NOW-10))
        series = load_windows(self.folder,NOW)
        self.assertEqual(series.observe(tick(),NOW)["volume_windows"],2)

    def test_first_upgrade_recovers_records_only_with_intact_evidence(self):
        old = [saved(t) for t in self.ticks]
        (self.folder/"decisions.1.jsonl").write_text(json.dumps(old[0])+"\n")
        tail = self.folder/"decisions.jsonl"
        tail.write_text("junk\n"+"\n".join(json.dumps(x) for x in old[1:]))
        self.assertEqual(load_windows(self.folder,NOW).observe(tick(),NOW)["volume_median_5m"],200)
        e = old[1]["evidence"]
        bad = [old[1]|change for change in (dict(mint=OTHER),dict(source="mock"),dict(mode="mock"),
               dict(roster="legacy"),dict(event="preview"),dict(evidence_hash="wrong"),dict(at=NOW+90),
               dict(evidence=e | {"volume_5m":99999}),dict(evidence=[]),dict(at=NOW-100))]
        tail.write_text("\n".join(json.dumps(r) for r in bad+[old[2]])+"\n{bad")
        result = load_windows(self.folder,NOW).observe(tick(),NOW)
        self.assertEqual((result["volume_windows"],result["volume_median_5m"]),(2,None))

    def test_malformed_oversized_or_inconsistent_file_is_cold(self):
        self.assertTrue(save_windows(self.folder,self.series,NOW-5))
        raw = json.loads(self.cache.read_text())
        payload = raw["data"]
        broken = ["not json","x"*(_MAX_BYTES+1),json.dumps(raw | {"checksum":"wrong"})]
        for values in ([], [[NOW-300,True]], [[NOW,10]], [[NOW-600,-1]],
                       [[NOW-700,10],[NOW-710,12]],[[NOW-300,1],[NOW-300,1]]):
            mutated = payload | {"pools":[[MINT,PAIR,values]]}
            broken.append(json.dumps({"data":mutated,"checksum":fingerprint(mutated)}))
        for content in broken:
            self.cache.write_text(content)
            self.assertFalse(load_windows(self.folder,NOW)._pools)
        with patch("data.volume_history.write_text",side_effect=OSError):
            self.assertFalse(save_windows(self.folder,self.series,NOW))

    def test_active_feed_cannot_be_overwritten(self):
        class Client:
            pass
        client = Client()
        other = Client()
        self.assertIs(attach_windows(client, self.series),self.series)
        self.assertIs(attach_windows(client, VolumeWindows()),self.series)
        self.assertEqual(record_volume(client,tick(),NOW)["volume_median_5m"],200)
        self.assertIsNone(record_volume(other,tick(),NOW)["volume_median_5m"])
