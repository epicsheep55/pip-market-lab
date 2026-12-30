"""Minimal offline child used by the supervisor heartbeat test.

Spawn must be able to publish its first heartbeat before the deliberately
short silence window. Importing a full application test here can itself
take longer than the simulated hang on a busy Windows host.
"""
import os
import time

from core.storage import exclusive, write


def hung_once(state, interval, limit, guardian_id):
    """Publish a single valid pulse and then stop making progress."""
    with exclusive(state / "supervisor.lock"):
        if (state / "first.json").exists():
            (state / "STOP").touch()
            return
        pulse = dict(pid=os.getpid(), guardian_pid=os.getppid(), guardian_id=guardian_id,
                     at=time.time(), state="running")
        write(state / "first.json", pulse)
        write(state / "supervisor.json", pulse)
        time.sleep(30)
