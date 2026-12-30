"""Brief Windows file replacement conflicts may be recoverable, invalid state is not."""
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from core.storage import read


def conflict(number):
    error = PermissionError()
    error.winerror = number
    return error


class PulseRead(TestCase):
    def test_fresh_read_after_share_conflict(self):
        for name in ("supervisor.json", "guardian.json", "status.json"):
            with patch("core.storage.time.sleep") as sleep, patch.object(
                    Path, "read_text", side_effect=[conflict(32), conflict(5), '{"at":7}']) as source:
                self.assertEqual(read(Path(name)), {"at":7})
                self.assertEqual(source.call_count, 3)
                self.assertEqual(sleep.call_count, 2)

    def test_conflict_is_bounded_and_never_cached(self):
        with patch("core.storage.time.sleep") as sleep, patch.object(
                Path, "read_text", side_effect=conflict(33)) as source:
            self.assertEqual(read(Path("supervisor.json")), {})
            self.assertEqual(source.call_count, 4)
            self.assertLess(sum(a.args[0] for a in sleep.call_args_list), .1)

    def test_other_failures_never_retry(self):
        for name, result in (("account-view.json", conflict(32)), ("signals.json", conflict(5)),
                             ("guardian.json", FileNotFoundError()), ("supervisor.json", "{}"),
                             ("supervisor.json", '{"at":'), ("guardian.json", conflict(123))):
            with patch("core.storage.time.sleep") as sleep, patch.object(
                    Path, "read_text", side_effect=[result, '{"at":7}']) as source:
                self.assertEqual(read(Path(name)), {})
                self.assertEqual(source.call_count, 1)
                sleep.assert_not_called()
