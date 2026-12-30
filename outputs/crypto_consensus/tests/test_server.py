"""Read-only dashboard checks using temporary snapshots and an ephemeral local port."""
from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from email.parser import BytesHeaderParser
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from core.models import AGENTS
from core.storage import encode, read, write
from dashboard.server import DashboardServer, dashboard_url, handler, serve_dashboard


def ballot(cycle, **changes):
    return {
        "at": 1_790_000_000 + cycle, "cycle": cycle, "event": "skip", "source": "live",
        "mint": "A" * 32, "symbol": "TEST", "price": .001, "yes": 11,
        "approved": False, "entered": False, "action": "Veto: RUG_GUARD", "amount": .50,
        "votes": [{"agent": name, "confidence": 88, "reason": "Sample reason",
                   "vote": "NO" if name == "RUG_GUARD" else "YES"} for name in AGENTS],
        "vetoes": ["RUG_GUARD"], "faults": [],
        "evidence": {"change_5m": 2.5, "liquidity_usd": 25100, "volume_5m": 1300,
                     "creator": "private field", "raw": "private field"},
        "plan": {"debug": "private field"}, "private": "private field", **changes,
    }


class ObservationHandlerTests(unittest.TestCase):
    """Exercise the full request handler without opening a socket."""
    def setUp(self):
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.reader = handler(self.state)

    def call(self, path="/api/observations", method="GET", reader=None, **headers):
        fields = {"Host": "localhost:8765", **headers}
        request = (f"{method} {path} HTTP/1.0\r\n" +
                   "".join(f"{key}: {value}\r\n" for key, value in fields.items()) + "\r\n")
        response = BytesIO()
        stream = SimpleNamespace(makefile=lambda *_: BytesIO(request.encode("ascii")),
                                 sendall=response.write, settimeout=lambda _: None)
        (reader or self.reader)(stream, ("127.0.0.1", 1), SimpleNamespace(server_port=8765))
        status, _, message = response.getvalue().partition(b"\r\n")
        meta, _, body = message.partition(b"\r\n\r\n")
        return int(status.split()[1]), BytesHeaderParser().parsebytes(meta), body

    def test_public_price_summary_has_normal_headers_and_no_private_fields(self):
        row = ballot(1, mode="live", at=time.time() - 500, yes=12, vetoes=[])
        for vote in row["votes"]:
            vote["vote"] = "YES"
        row["evidence"].update(source="live", mint=row["mint"], symbol=row["symbol"],
                               pair="B" * 43, price=row["price"], observed_at=row["at"] - 1)
        path = self.state / "decisions.jsonl"
        path.write_text(encode(row) + "\n", encoding="utf8")
        status, headers, body = self.call()
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "application/json")
        self.assertEqual(headers["Cache-Control"], "no-store")
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertEqual(headers["Referrer-Policy"], "no-referrer")
        self.assertIn("connect-src 'self'", headers["Content-Security-Policy"])
        self.assertIsNone(headers["Access-Control-Allow-Origin"])
        self.assertEqual(int(headers["Content-Length"]), len(body))
        self.assertNotIn(b"private field", body)
        self.assertNotIn(b"Sample reason", body)
        self.assertEqual(json.loads(body)["rows"][0]["yes"], 12)
        self.assertEqual(list(self.state.iterdir()), [path])

    @patch("dashboard.server.observations")
    def test_observations_only_with_local_get_and_never_part_of_status(self, collect):
        for headers in ({"Host": "foreign.invalid"}, {"Origin": "https://foreign.invalid"},
                        {"Sec-Fetch-Site": "cross-site"}):
            self.assertEqual(self.call(**headers)[0], 403)
        for method in ("POST", "PUT", "DELETE", "OPTIONS", "PATCH", "HEAD"):
            self.assertEqual(self.call(method=method)[0], 501)
        self.assertEqual(self.call("/api/observations/extra")[0], 404)
        self.assertEqual(json.loads(self.call("/api/status")[2]), {"status": {}, "supervisor": {}})
        collect.assert_not_called()
        self.assertEqual(list(self.state.iterdir()), [])

    @patch("dashboard.server.time")
    @patch("dashboard.server.observations")
    def test_refresh_coalesces_concurrent_readers_and_is_local_to_handler(self, collect, timer):
        timer.monotonic.return_value = 100
        def compute(state):
            time.sleep(.01)  # Other requests arrive before the first result is encoded.
            return {"reviews": 3}
        collect.side_effect = compute
        with ThreadPoolExecutor(max_workers=6) as pool:
            bodies = list(pool.map(lambda _: self.call()[2], range(6)))
        self.assertEqual(len(set(bodies)), 1)
        self.assertEqual(json.loads(bodies[0]), {"reviews": 3})
        collect.assert_called_once_with(self.state)
        timer.monotonic.return_value = 154.99
        self.assertEqual(self.call()[2], bodies[0])
        collect.assert_called_once()
        self.call(reader=handler(self.state / "other"))
        collect.assert_called_with(self.state / "other")
        timer.monotonic.return_value = 155
        self.call()
        self.assertEqual(collect.call_count, 3)

    @patch("dashboard.server.time")
    @patch("dashboard.server.observations")
    def test_refresh_error_or_oversized_body_does_not_serve_old_data(self, collect, timer):
        timer.monotonic.return_value = 1
        collect.side_effect = [{"reviews": 17}, OSError("private field"),
                               {"rows": ["x" * 16384]}, {"reviews": 23}]
        self.assertEqual(json.loads(self.call()[2]), {"reviews": 17})
        timer.monotonic.return_value = 56
        for _ in range(2):
            code, _, body = self.call()
            self.assertEqual(code, 503)
            self.assertNotIn(b"private field", body)
        self.assertEqual(json.loads(self.call()[2]), {"reviews": 23})


class DashboardHTTPTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler(self.state))
        self.addCleanup(server.server_close)
        self.port = server.server_port
        self.host = f"127.0.0.1:{self.port}"
        thread = threading.Thread(target=server.serve_forever, args=(.015,), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(server.shutdown)

    def request(self, path, method="GET", **headers):
        client = HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            client.request(method, path, headers=headers)
            response = client.getresponse()
            return response.status, response.headers, response.read()
        finally:
            client.close()

    def get(self, path, mime="application/json", **headers):
        status, meta, body = self.request(path, **headers)
        self.assertEqual(status, 200)
        self.assertEqual(meta.get_content_type(), mime)
        self.assertEqual(int(meta["Content-Length"]), len(body))
        self.assertEqual(meta["Cache-Control"], "no-store")
        self.assertEqual(meta["X-Content-Type-Options"], "nosniff")
        self.assertEqual(meta["Referrer-Policy"], "no-referrer")
        self.assertIsNone(meta["Access-Control-Allow-Origin"])
        for directive in ("default-src 'none'", "script-src 'self'", "connect-src 'self'",
                          "frame-ancestors 'none'", "form-action 'none'"):
            self.assertIn(directive, meta["Content-Security-Policy"])
        return json.loads(body) if mime == "application/json" else body

    def test_only_bundled_assets_are_served(self):
        for route, mime in (("/", "text/html"), ("/app.js", "text/javascript"),
                            ("/funding", "text/html"), ("/funding.css", "text/css"),
                            ("/funding.js", "text/javascript"),
                            ("/benchmark", "text/html"), ("/benchmark.css", "text/css"),
                            ("/benchmark.js", "text/javascript"),
                            ("/app.css", "text/css"), ("/manrope.woff2", "font/woff2"),
                            ("/icon.svg", "image/svg+xml")):
            with self.subTest(route=route):
                self.assertGreater(len(self.get(route, mime)), 50)

    def test_no_runtime_config_or_file_browsing(self):
        for filename in ("paper.json", ".env", "decisions.jsonl", "worker_errors.jsonl"):
            (self.state / filename).write_text("private field", encoding="utf-8")
        for path in ("/.env", "/runtime/live/paper.json", "/paper.json", "/app.js/../.env",
                     "/%2e%2e/%2eenv", "/api/decisions.jsonl", "/worker_errors.jsonl",
                     "/..%5c.env", "/api/status/../paper.json", "/main.py", "/api/orders"):
            with self.subTest(path=path):
                status, _, body = self.request(path)
                self.assertEqual(status, 404)
                self.assertNotIn(b"private field", body)
        self.assertEqual(self.get("/api/status?file=.env"), {"status": {}, "supervisor": {}})

    def test_host_origin_and_fetch_site(self):
        for name in (self.host, f"localhost:{self.port}"):
            self.assertEqual(self.get("/api/market", Host=name, Origin="http://" + name), {})
        for headers in ({"Host": "unrelated.invalid"}, {"Host": "127.0.0.1:0"},
                        {"Origin": "https://unrelated.invalid"}, {"Origin": "null"},
                        {"Sec-Fetch-Site": "cross-site"}):
            for path in ("/api/status", "/api/market", "/api/decisions", "/api/observations", "/app.js",
                         "/funding", "/funding.js", "/funding.css",
                         "/benchmark", "/benchmark.js", "/benchmark.css"):
                with self.subTest(path=path, headers=headers):
                    self.assertEqual(self.request(path, **headers)[0], 403)

    def test_unsupported_methods_never_modify_files(self):
        write(self.state / "status.json", {"phase": "watching"})
        for method in ("POST", "PUT", "DELETE", "PATCH", "OPTIONS"):
            with self.subTest(method=method):
                self.assertIn(self.request("/api/status", method)[0], (403, 405, 501))
                self.assertIn(self.request("/api/observations", method)[0], (403, 405, 501))
                self.assertIn(self.request("/funding", method)[0], (403, 405, 501))
                self.assertIn(self.request("/benchmark", method)[0], (403, 405, 501))
        self.assertEqual(read(self.state / "status.json"), {"phase": "watching"})
        self.assertEqual(list(self.state.iterdir()), [self.state / "status.json"])

    def test_empty_then_valid_then_corrupt_snapshots(self):
        self.assertEqual(self.get("/api/status"), {"status": {}, "supervisor": {}})
        self.assertEqual(self.get("/api/decisions"), {"rows": []})
        status = {"cycle": 7, "at": 10, "run_id": "t", "portfolio": {"equity": 10}}
        supervisor = {"state": "restarting", "at": 20, "run_id": "t", "restarts": 1}
        market = {"at": 10, "charts": {"SOL": [[0, 12, 13, 11, 12, 55]]}}
        for name, data in (("status", status), ("supervisor", supervisor), ("market", market)):
            write(self.state / f"{name}.json", data)
        self.assertEqual(self.get("/api/status"), {"status": status, "supervisor": supervisor})
        self.assertEqual(self.get("/api/market"), market)
        (self.state / "status.json").write_bytes(b'{"cycle":8,')
        (self.state / "market.json").write_bytes(b"[]")
        self.assertEqual(self.get("/api/status"), {"status": {}, "supervisor": supervisor})
        self.assertEqual(self.get("/api/market"), {})

    def test_untrusted_symbol_is_data_while_private_fields_are_excluded(self):
        symbol = '<b title="ticker">☁</b>'
        entry = ballot(11, symbol=symbol)
        (self.state / "decisions.jsonl").write_text(encode(entry), encoding="utf-8")
        data = self.get("/api/decisions")
        self.assertNotIn("private field", encode(data))
        self.assertEqual(len(data["rows"]), 1)
        row = data["rows"][0]
        self.assertEqual(row["symbol"], symbol)
        self.assertEqual(row["votes"], entry["votes"])
        self.assertEqual(row["vetoes"], ["RUG_GUARD"])
        for field in ("change_5m", "liquidity_usd", "volume_5m"):
            self.assertEqual(row[field], entry["evidence"][field])

    def test_live_history_ignores_partial_writes_and_non_decisions(self):
        yes_votes = [{**v, "vote": "YES"} for v in ballot(1)["votes"]]
        lines = [encode(ballot(1)), encode(ballot(2, source="mock")),
                 encode(ballot(3, event="preview")), encode(ballot(4, event="exit")),
                 "[]", "null", encode(ballot(5, event="buy", entered=True, approved=True,
                                             action="Paper buy", votes=yes_votes, vetoes=[],
                                             yes=12)), '{"event":"skip","at":']
        (self.state / "decisions.jsonl").write_text("\n".join(lines), encoding="utf-8")
        rows = self.get("/api/decisions")["rows"]
        self.assertEqual([r["cycle"] for r in rows], [5, 1])
        self.assertTrue(rows[0]["entered"])

    def test_history_across_rotation_is_newest_first_and_bounded(self):
        older = "\n".join(encode(ballot(i)) for i in range(85))
        latest = "\n".join(encode(ballot(i)) for i in range(85, 90))
        (self.state / "decisions.1.jsonl").write_text(older, encoding="utf-8")
        (self.state / "decisions.jsonl").write_text(latest, encoding="utf-8")
        rows = self.get("/api/decisions")["rows"]
        self.assertEqual([r["cycle"] for r in rows], list(range(89, 9, -1)))

    def test_tail_cut_mid_record_preserves_following_complete_decisions(self):
        lines = [encode(ballot(1)), encode(ballot(2, raw="x" * 700_000)), encode(ballot(3))]
        (self.state / "decisions.jsonl").write_text("\n".join(lines), encoding="utf-8")
        rows = self.get("/api/decisions")["rows"]
        self.assertEqual([r["cycle"] for r in rows], [3])

    def test_malformed_ballots_skipped_but_missing_evidence_fields_are_unknown(self):
        records = [ballot(1), ballot(2, votes=None), ballot(3, votes=[None]),
                   ballot(4, vetoes=None), ballot(5, vetoes=[{}]),
                   ballot(6, evidence=None), ballot(7, evidence=["invalid"])]
        (self.state / "decisions.jsonl").write_text(
            "\n".join(map(encode, records)), encoding="utf-8")
        rows = self.get("/api/decisions")["rows"]
        self.assertEqual([r["cycle"] for r in rows], [7, 6, 1])
        for row in rows[:2]:
            for name in ("change_5m", "liquidity_usd", "volume_5m"):
                self.assertIsNone(row[name])


class DashboardDiscoveryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = Path(folder.name)

    def test_second_scanner_cannot_take_the_first_dashboard_port(self):
        with DashboardServer(("127.0.0.1", 0), handler(self.state)) as first:
            with self.assertRaises(OSError):
                with DashboardServer(first.server_address, handler(self.state)):
                    self.fail("Two dashboards share a port")
            self.assertTrue(first.socket.fileno() >= 0)

    def test_explicit_preview_port_stays_in_local_range(self):
        for invalid in (8764, 8776, None, "8765", True):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                with serve_dashboard(self.state, ports=(invalid,)):
                    self.fail("Invalid port accepted")

    def test_only_current_supervisors_loopback_url_is_advertised(self):
        self.assertIsNone(dashboard_url(self.state))
        write(self.state / "ui.json", {"pid": os.getpid(), "port": 8768})
        for state in ("starting", "running", "restarting", "stopped"):
            write(self.state / "supervisor.json",
                  {"pid": os.getpid(), "at": time.time(), "state": state})
            expected = None if state == "stopped" else "http://127.0.0.1:8768/"
            self.assertEqual(dashboard_url(self.state), expected)
        write(self.state / "supervisor.json",
              {"pid": os.getpid(), "at": time.time(), "state": "running"})
        for pid, port in ((os.getpid() + 1, 8768), (os.getpid(), 8776), (os.getpid(), 8764),
                          (os.getpid(), "8768"), (os.getpid(), None)):
            write(self.state / "ui.json", {"pid": pid, "port": port})
            self.assertIsNone(dashboard_url(self.state))

    def test_port_exhaustion_leaves_supervisor_free_to_continue(self):
        with patch("dashboard.server.DashboardServer", side_effect=OSError) as factory:
            with serve_dashboard(self.state) as port:
                self.assertIsNone(port)
                self.assertEqual(read(self.state / "ui.json"), {"port": None, "pid": os.getpid()})
        self.assertEqual([call.args[0] for call in factory.call_args_list],
                         [("127.0.0.1", port) for port in range(8765, 8776)])

    @patch("time.time", return_value=1_800_000_000)
    def test_heartbeat_must_be_recent_and_allow_only_small_forward_skew(self, now):
        write(self.state / "ui.json", {"pid": os.getpid(), "port": 8765})
        supervisor = {"pid": os.getpid(), "state": "running"}
        write(self.state / "supervisor.json", supervisor)
        self.assertIsNone(dashboard_url(self.state))
        for age, valid in ((-5.01, False), (-5, True), (0, True), (30, True), (30.01, False)):
            with self.subTest(age=age):
                write(self.state / "supervisor.json", {**supervisor, "at": now() - age})
                expected = "http://127.0.0.1:8765/" if valid else None
                self.assertEqual(dashboard_url(self.state), expected)
        for timestamp in (None, "1800000000", [], False):
            with self.subTest(timestamp=timestamp):
                write(self.state / "supervisor.json", {**supervisor, "at": timestamp})
                self.assertIsNone(dashboard_url(self.state))

    def test_pid_must_be_a_positive_integer_even_when_values_match(self):
        for fields in ({}, {"pid": None}, {"pid": "123"}, {"pid": 0}, {"pid": -1},
                       {"pid": True}, {"pid": 123.0}):
            with self.subTest(fields=fields):
                write(self.state / "ui.json", {**fields, "port": 8765})
                write(self.state / "supervisor.json",
                      {**fields, "state": "running", "at": time.time()})
                self.assertIsNone(dashboard_url(self.state))
