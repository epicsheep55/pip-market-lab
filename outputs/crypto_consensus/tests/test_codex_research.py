"""Local read-only integrations. No real credentials, accounts or network."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch

import httpx

import codex_research as service
import main
from core.health import health, ballots
from core.models import AGENTS
from core.storage import write
from data import local_access
from live.tokens import WSOL


class HealthReport(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.at = time.time()
        self.private = "sensitive-private-fixture"
        self.guard = dict(state="running", pid=100, supervisor_pid=200,
                          guardian_id="gen1", started_at=self.at, at=self.at)
        self.supervisor = dict(state="running", pid=200, worker_pid=300, run_id="r1",
                               guardian_id="gen1", guardian_pid=100, at=self.at,
                               started_at=self.at, online=12, message=self.private)
        voters = {n: dict(pid=400+i, last_pid=400+i, last_at=self.at, last_source="live", state="ready",
                          last_vote="YES", ballots=1, heartbeat=self.at) for i, n in enumerate(AGENTS)}
        votes = [dict(agent=n, vote="YES", confidence=80, reason=self.private) for n in AGENTS]
        self.status = dict(pid=300, run_id="r1", at=self.at, progress_at=self.at, interval=30,
                           workers=voters, phase="watching", sources={"GMGN":self.private, "Jupiter": "5/5 USD marks"},
                           portfolio={"wallet": self.private, "balance": self.private}, mode="live",
                           paper=False, cycle=3, scans=[
                           dict(mint=WSOL, yes=12, faults=[], at=self.at, source="live", approved=True,
                                cycle=3, votes=votes)])
        self.save()

    def save(self):
        for file, obj in (("status", self.status), ("supervisor", self.supervisor), ("guardian", self.guard)):
            write(self.path / (file+".json"), obj)

    def test_private_values_never_exposed(self):
        for info in (health(self.path), ballots(self.path)):
            self.assertNotIn(self.private, json.dumps(info))
        self.assertEqual(health(self.path)["workers_with_recent_ballots"],12)
        self.assertTrue(health(self.path)["healthy"])
        self.assertEqual(len(ballots(self.path)["reviews"][0]["ballots"]),12)
        self.assertEqual(health(self.path)["gmgn"],"unconfirmed")

    def test_generation_identity_not_wrapper_pid(self):
        self.assertTrue(main.started(self.at, self.guard, self.supervisor, self.status))
        self.assertFalse(main.started(self.at+.01, self.guard, self.supervisor, self.status))
        for mapping, field, bad in ((self.guard,"guardian_id","stale"), (self.guard,"pid",101),
                                    (self.supervisor,"worker_pid",301), (self.status,"paper",True),
                                    (self.status,"run_id","previous")):
            original=mapping[field]
            mapping[field]=bad
            self.save()
            self.assertFalse(main.started(self.at,self.guard,self.supervisor,self.status))
            self.assertFalse(health(self.path)["healthy"])
            self.assertFalse(ballots(self.path)["current"])
            mapping[field]=original

    def test_replace_and_duplicate_processes(self):
        self.status["workers"]["WHALE_TRACKER"]["pid"]=800
        self.save()
        report=health(self.path)
        self.assertEqual(report["workers_online"],12)
        self.assertEqual(report["workers_with_recent_ballots"],11)
        self.assertFalse(report["healthy"])
        self.assertFalse(ballots(self.path)["current"])
        self.status["workers"]["WHALE_TRACKER"]["pid"] = self.status["workers"]["DEV_WATCHER"]["pid"]
        self.save()
        self.assertFalse(health(self.path)["healthy"])
        self.assertFalse(ballots(self.path)["current"])

    def test_market_labels_use_only_the_confirmed_roster(self):
        from agents.strength import MARKET
        self.status.update(roster=MARKET)
        self.save()
        self.assertFalse(ballots(self.path)["current"])
        row = self.status["scans"][0]
        row["roster"] = MARKET
        self.save()
        event = ballots(self.path)["reviews"][0]
        self.assertEqual(len(event["ballots"]), 12)
        self.assertTrue({"PRICE_STRENGTH", "POOL_STABILITY", "HOLDER_STABILITY"} <= set(event["ballots"]))
        self.assertNotIn("social_sample", event)
        next(v for v in row["votes"] if v["agent"] == "DEV_WATCHER")["vote"] = "NO"
        row["yes"] = 11
        self.save()
        self.assertFalse(ballots(self.path)["reviews"][0]["approved"])

    def test_previous_worker_ballots_never_current_on_replacement(self):
        self.status["workers"]["WHALE_TRACKER"].update(started_at=self.at+.2, last_at=self.at+.3)
        self.save()
        self.assertFalse(ballots(self.path, self.at+1)["current"])
        self.status["scans"][0]["at"] = self.at+.4
        self.save()
        self.assertTrue(ballots(self.path, self.at+1)["current"])

    def test_stale_incomplete_and_wrong_source_ballots_excluded(self):
        for key, bad in (("last_at", self.at-240), ("last_vote", None), ("last_source","mock"),
                         ("started_at", "unknown"), ("started_at", self.at+.5)):
            worker = self.status["workers"]["DEV_WATCHER"]
            prior = dict(worker)
            worker[key] = bad
            self.save()
            self.assertFalse(health(self.path)["healthy"])
            self.assertEqual(health(self.path)["without_recent_ballot"], ["DEV_WATCHER"])
            self.assertFalse(ballots(self.path)["current"])
            self.status["workers"]["DEV_WATCHER"] = prior

    def test_prices_and_executable_size_previews_reported_separately(self):
        result = health(self.path)
        self.assertTrue(result["jupiter_recent_prices"])
        self.assertFalse(result["jupiter_recent_quotes"])
        self.status["sources"]["Jupiter"] += " · two-way quote"
        self.save()
        self.assertTrue(health(self.path)["jupiter_recent_quotes"])

    def test_stops_and_timeouts(self):
        self.assertFalse(health(self.path,self.at+12)["healthy"])
        (self.path/"STOP").touch()
        self.assertFalse(health(self.path)["healthy"])
        with patch.object(main,"STATE",self.path),patch("subprocess.Popen") as starter,patch("builtins.print"):
            self.assertFalse(main.start(30,3,respect_stop=True))
            starter.assert_not_called()
        self.assertTrue((self.path/"STOP").exists())

    def test_counter_does_not_forge_approval(self):
        next(v for v in self.status["scans"][0]["votes"] if v["agent"] == "RUG_GUARD")["vote"] = "NO"
        self.save()
        event=ballots(self.path)["reviews"][0]
        self.assertEqual(event["yes"],11)
        self.assertEqual(event["vetoes"],["RUG_GUARD"])
        self.assertFalse(event["approved"])
        self.assertTrue(event["faults"])

    def test_distinct_channel_ballots_are_not_merged_or_renamed(self):
        scan = self.status["scans"][0]
        for dissent in ({"X_SENTIMENT"}, {"TG_SCANNER"}, {"MIGRATION"},
                        {"X_SENTIMENT", "TG_SCANNER"},
                        {"X_SENTIMENT", "TG_SCANNER", "DEV_WATCHER"}):
            with self.subTest(dissent=dissent):
                for vote in scan["votes"]:
                    vote["vote"] = "NO" if vote["agent"] in dissent else "YES"
                scan.update(yes=12-len(dissent), approved=len(dissent) <= 2)
                self.save()
                report = ballots(self.path)
                self.assertTrue(report["current"])
                event, = report["reviews"]
                self.assertEqual(set(event["ballots"]), set(AGENTS))
                self.assertEqual({name for name, value in event["ballots"].items() if value == "NO"},
                                 dissent)
                self.assertEqual(event["yes"], 12-len(dissent))
                self.assertIs(event["approved"], len(dissent) <= 2)
                self.assertFalse(event["faults"])
                self.assertNotIn(self.private, json.dumps(report))

    def test_duplicate_social_ballot_cannot_replace_the_other_channel(self):
        votes = self.status["scans"][0]["votes"]
        next(v for v in votes if v["agent"] == "TG_SCANNER")["agent"] = "X_SENTIMENT"
        self.save()
        event, = ballots(self.path)["reviews"]
        self.assertTrue(event["faults"])
        self.assertFalse(event["approved"])
        self.assertEqual(event["ballots"]["TG_SCANNER"], "NO")
        self.assertEqual(event["ballots"]["X_SENTIMENT"], "NO")

    def test_independent_coverage_uses_explicit_flags_only(self):
        scan = self.status["scans"][0]
        # A legacy combined sample cannot prove either independent channel.
        scan["social_coverage"] = True
        fields = ("x", "tg", "migration", "quote", "volume")
        self.save()
        event, = ballots(self.path)["reviews"]
        self.assertTrue(all(event[name + "_sample"] is False for name in fields))
        for present in fields:
            with self.subTest(present=present):
                for name in fields:
                    scan[name + "_coverage"] = True if name == present else self.private
                self.save()
                event, = ballots(self.path)["reviews"]
                self.assertEqual({name for name in fields if event[name + "_sample"]}, {present})
                self.assertNotIn(self.private, json.dumps(event))

    def test_unknown_worker_cannot_fill_the_telegram_slot(self):
        workers = self.status["workers"]
        workers["RETIRED_ROLE"] = workers.pop("TG_SCANNER")
        self.save()
        report = health(self.path)
        self.assertFalse(report["healthy"])
        self.assertEqual(report["workers_online"], 11)
        self.assertEqual(report["without_recent_ballot"], ["TG_SCANNER"])
        self.assertFalse(ballots(self.path)["current"])

    def test_no_status_is_an_offline_state(self):
        (self.path/"status.json").unlink()
        (self.path/"guardian.json").write_text("broken",encoding="utf8")
        self.assertFalse(health(self.path)["healthy"])
        self.assertFalse(ballots(self.path)["current"])


class ReadBridge(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.requests=[]
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(service, "STATE", self.state))
        self.enterContext(patch.dict(os.environ,{},clear=True))
        self.enterContext(patch.object(service,"refresh_query_access"))
        def deny(request):
            self.requests.append(request)
            raise AssertionError("Unexpected HTTP read")
        self.client=await self.enterAsyncContext(httpx.AsyncClient(transport=httpx.MockTransport(deny)))
        self.svc=service.Bridge(self.client)
        self.assertIn("error",await self.ask("tools/list"))
        await self.ask("initialize", {"protocolVersion":"2025-06-18"})
        await self.svc.reply({"jsonrpc":"2.0","method":"notifications/initialized"})

    async def ask(self, method, params=None):
        return await self.svc.reply({"jsonrpc":"2.0","id":1,"method": method, "params":params or {}})

    async def test_exact_tools(self):
        result=(await self.ask("tools/list"))["result"]["tools"]
        self.assertEqual({t["name"] for t in result},
                         {"pip_health","pip_latest_votes","gmgn_token_research","jupiter_quote_check"})
        for t in result:
            self.assertTrue(t["annotations"]["readOnlyHint"])
            self.assertFalse(t["annotations"]["destructiveHint"])
            self.assertFalse(t["inputSchema"]["additionalProperties"])

    async def test_empty_scanner_does_not_invent_a_ballot(self):
        reply = await self.ask("tools/call", {"name": "pip_latest_votes", "arguments": {}})
        self.assertFalse(reply["result"]["isError"])
        data = json.loads(reply["result"]["content"][0]["text"])
        self.assertEqual(data, {"current": False, "reviews": []})
        self.assertEqual(self.requests, [])

    async def test_rejects_nonresearch_and_unknown_inputs(self):
        calls = (("withdraw", {}), ("arm", {}), ("sign",{"amount":1}),("submit",{}),
                 ("gmgn_token_research", {"mint":WSOL,"privateKey":"invalid"}),
                 ("jupiter_quote_check", {"taker":"none","mint":WSOL}),
                 ("pip_latest_votes",{"path":"fake"}), ("pip_health",{"token":1}),
                 ("gmgn_token_research", {"mint":"https://example.invalid"}),
                 ("gmgn_token_research", {"mint":None}))
        for name, args in calls:
            result=await self.ask("tools/call",{"name":name,"arguments":args})
            self.assertEqual(result["error"]["code"],-32602)
        self.assertEqual(self.requests,[])

    async def test_missing_key_no_public_request(self):
        r=await self.ask("tools/call",{"name":"gmgn_token_research","arguments":{"mint":WSOL}})
        self.assertEqual(json.loads(r["result"]["content"][0]["text"])["status"],"off")
        self.assertEqual(self.requests,[])

    async def test_no_exception_data_on_wire(self):
        with patch.object(service,"round_trip",AsyncMock(side_effect=RuntimeError("private-value"))):
            r=await self.ask("tools/call",{"name":"jupiter_quote_check","arguments":{"mint":WSOL}})
        self.assertTrue(r["result"]["isError"])
        self.assertNotIn("private-value",json.dumps(r))

    def test_real_stdio_isolated_read_only_handshake(self):
        with tempfile.TemporaryDirectory() as tmp:
            env = {k: v for k,v in BASE.items() if k in ("SYSTEMROOT","TEMP","TMP","PATH","WINDIR")}
            env["LOCALAPPDATA"]=tmp
            packets=[{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25"}},
                     {"jsonrpc":"2.0","method":"notifications/initialized"},
                     {"jsonrpc":"2.0","id":2,"method":"tools/list"}]
            stdin="\n".join(map(json.dumps,packets))+"\n"
            p=subprocess.run([sys.executable,"-I","-B","-X","utf8","-u",str(service.ROOT/"codex_research.py")],
                             text=True,capture_output=True,input=stdin,cwd=tmp,env=env,timeout=12)
            self.assertEqual(p.returncode,0,p.stderr)
            results=[json.loads(line) for line in p.stdout.splitlines()]
            self.assertEqual(len(results),2)
            self.assertEqual(len(results[1]["result"]["tools"]),4)


BASE={k.upper():v for k,v in os.environ.items() if k.upper() in {"SYSTEMROOT","TEMP","TMP","PATH","WINDIR"}}


class KeySetup(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(local_access,"directory",return_value=self.tmp))
        self.enterContext(patch.object(local_access,"_managed",False))
        self.enterContext(patch.dict(os.environ, {"GMGN_API_KEY":"","ENABLE_GMGN":""}))

    def test_only_public_pem_retained(self):
        pem=local_access.public_key()
        self.assertEqual(pem,local_access.public_key())
        self.assertEqual(len(base64.b64decode(pem.splitlines()[1])),44)
        self.assertEqual([p.name for p in self.tmp.iterdir()],["gmgn-query-public.pem"])
        self.assertNotIn("PRIVATE",pem)

    def test_cannot_mistake_recovery_phrase_for_query_key(self):
        for bad in ("one two three four five six", "-----BEGIN PRIVATE KEY-----","A"*88,
                    "A"*513,"0x"+"2"*32,"[1,2,3,4,5,6,7]","invalid\napi-key"):
            with self.assertRaises(ValueError):
                local_access.save_key(bad)
        self.assertFalse(list(self.tmp.iterdir()))

    @unittest.skipUnless(os.name=="nt","DPAPI profile test")
    def test_query_credential_rotation_offline(self):
        key="example-only-never-valid-0000"
        local_access.save_key(key)
        f=self.tmp/"gmgn-read.dpapi"
        self.assertNotIn(key.encode("ascii"),f.read_bytes())
        local_access.refresh_query_access()
        self.assertEqual(os.environ["GMGN_API_KEY"],key)
        self.assertEqual(os.environ["ENABLE_GMGN"],"true")
        local_access.save_key(key+"x")
        local_access.refresh_query_access()
        self.assertEqual(os.environ["GMGN_API_KEY"],key+"x")
        f.write_bytes(b"not a profile blob")
        local_access.refresh_query_access()
        self.assertNotIn("GMGN_API_KEY",os.environ)
        self.assertNotIn("ENABLE_GMGN",os.environ)

    def test_explicit_disable_wins(self):
        os.environ["ENABLE_GMGN"]="false"
        with patch.object(local_access,"_read_saved") as reader:
            local_access.refresh_query_access()
            reader.assert_not_called()
