"""A public verification can expire earlier than either market quote."""
from types import SimpleNamespace
from unittest import TestCase

from core.quote_monitor import summarize_quotes, validated_monitor
from data.reference_rate import Stamp
from data.reference_deadline import capture_deadline, deadline_at


class ReferenceDeadline(TestCase):
    def setUp(self):
        self.c = SimpleNamespace(mint="a",pair="p",observed_at=9995,migration_at=9998,
            migration_verified=True,quote_at=10000,exit_quote_at=10002.1,quote_full=True)
        self.p = SimpleNamespace(mint_clock=Stamp(10000,0,0,0),
                                 price_clock=Stamp(9999,0,0,0))
        self.row = dict(source="live",cycle=3,at=10002.2,quote_at=10000,exit_quote_at=10002.1,
            quote_status="Two-way quote checked",quote_coverage=True,reference_only=True)
        self.status = dict(mode="live",paper=False,cycle=3,at=10033.2)

    def test_stalled_publication_retains_history_but_not_freshness(self):
        b=capture_deadline(self.c,self.p,now=10000,tick_ns=0)
        reviewed=deadline_at(b,self.c,now=10002.2,tick_ns=2200000000)
        cap=deadline_at(b,self.c,now=10033.2,tick_ns=33200000000,
                        previous=(10002.2,2200000000,reviewed))
        self.assertEqual(cap,10030)
        r=dict(self.row,fixed_reference=True,reference_fresh_until=cap)
        state=dict(self.status,scans=[r])
        state["quote_monitor"]=summarize_quotes(state)
        self.assertEqual(validated_monitor(state)["fresh_until"],10030)
        self.assertLess(state["quote_monitor"]["fresh_until"],state["at"])
        self.assertEqual(state["quote_monitor"]["complete"],1)
        mixed=summarize_quotes(dict(self.status, scans=[r,self.row]))
        self.assertEqual(mixed["fresh_until"],10060)
        self.assertEqual(mixed["complete"],2)

    def test_weakest_public_input_and_clock_stall(self):
        self.p.price_clock=Stamp(9999,0,51,48)
        b=capture_deadline(self.c,self.p,now=10000,tick_ns=0)
        self.assertEqual(deadline_at(b,self.c,now=10003,tick_ns=3000000000),10008)
        self.assertEqual(deadline_at(b,self.c,now=10003,tick_ns=7000000000),10004)
        self.c.pair="different"
        self.assertIsNone(deadline_at(b,self.c,now=10003,tick_ns=3000000000))

    def test_no_partial_reference_is_accepted(self):
        for patch in (dict(fixed_reference=True), dict(reference_fresh_until=10020),
                      dict(fixed_reference=True,reference_fresh_until=10031),
                      dict(fixed_reference=True,reference_fresh_until=None),
                      dict(fixed_reference=True,reference_fresh_until=10030,reference_only=False)):
            self.assertEqual(summarize_quotes(dict(self.status,scans=[self.row|patch])),{})
