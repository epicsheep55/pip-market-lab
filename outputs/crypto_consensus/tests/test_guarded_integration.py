"""Exercise the offline twelve-worker scenarios with the production monitor gates.

The base scenarios supply inert transaction objects and mock every network call.
The two OS locks and all state here belong to their disposable directory.
"""
from __future__ import annotations

from functools import partial
import os
import time
from unittest.mock import patch

from core.storage import exclusive, write
from live.admission import monitor_identity
from live.session import Session
from live.tokens import TOKEN_PROGRAM
from tests import test_mainnet_integration as scenarios


class _ReopenedSession(Session):
    """Bind the test's replacement session to the same verified monitor pair."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.monitor = monitor_identity(self.state)


class GuardedIntegrationTests(scenarios.CoordinatedTests):
    """Run the existing approval, receipt, stop, and watch-only flows once each."""

    def setUp(self):
        super().setUp()
        self.enterContext(exclusive(self.state / "guardian.lock"))
        self.enterContext(exclusive(self.state / "supervisor.lock"))
        self.enterContext(exclusive(self.state / "worker.lock"))
        self.pulse()
        self.session.monitor = monitor_identity(self.state)
        self.assertIsNotNone(self.session.monitor)
        self.enterContext(patch.object(scenarios, "Session", _ReopenedSession))
        verified = partial(scenarios.strong, token_program=TOKEN_PROGRAM, mint_check="verified")
        self.enterContext(patch.object(scenarios, "strong", verified))

    def pulse(self):
        now = time.time()
        common = {"guardian_id": "9" * 32, "at": now, "state": "running"}
        write(self.state / "guardian.json", {**common, "pid": 401, "supervisor_pid": 402})
        write(self.state / "supervisor.json", {
            **common, "guardian_pid": 401, "pid": 402, "worker_pid": os.getpid(),
            "run_id": self.run_id, "online": 12,
        })
