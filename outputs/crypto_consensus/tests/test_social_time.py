"""Offline credit and deadline isolation."""
import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from data import weir_quota as quota

AT = 1_800_000_000


class SourceBudget(unittest.IsolatedAsyncioTestCase):
    async def test_search_room_isolated_and_does_not_apply_on_active_wallet_work(self):
        book=dict(funded=True,authorized=True,armed=True,positions=[],pending=False)
        def room(changes,now=AT):
            return quota.search_room(book|changes,start=AT-7,now=now,period=30,selected=True)
        async def read():
            return quota.seconds()
        normal=asyncio.create_task(read())
        with room({}):
            self.assertEqual(await asyncio.to_thread(quota.seconds),18.)
            self.assertEqual(await normal,8.4)
        self.assertEqual(quota.seconds(),8.4)
        for b in [dict(positions=[1]),dict(pending=True),dict(stale=True),dict(armed=False),dict(reference_only=True),dict(halt_until=1)]:
            with room(b):
                self.assertEqual(quota.seconds(),8.4)
        with room({},now=AT+18):
            self.assertEqual(quota.seconds(),8.4)

    async def test_spare_time_can_receive_late_last_receipt_and_keeps_ceiling(self):
        book=dict(funded=True,authorized=True,armed=True,positions=[],pending=False)
        with tempfile.TemporaryDirectory()as tmp,patch.object(quota,'_PATH',Path(tmp)/"quota.db"):
            sample=quota.start(50,AT,early=True)
            quota.reserve(sample,1,AT+1,1800)
            with self.assertRaises(quota.QuotaError):
                quota.settle(sample,1,4,AT+11,1800)
            with quota.search_room(book,start=AT-3,now=AT,period=30,selected=True):
                quota.settle(sample,1,4,AT+11,1800)
                quota.reserve(sample,2,AT+12,1800)
                quota.settle(sample,2,1,AT+14,1800)
                with self.assertRaises(quota.QuotaError):
                    quota.reserve(sample,3,AT+20,1800)
            self.assertEqual(quota.start(50,AT+2000).remaining,45)
