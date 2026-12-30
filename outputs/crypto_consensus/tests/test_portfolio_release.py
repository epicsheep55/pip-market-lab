"""Public entry points must fail before a wallet or data source can load."""
import io
from contextlib import redirect_stderr, redirect_stdout
import unittest
from unittest.mock import patch

import main


class PublicEntrypoints(unittest.TestCase):
    def test_default_is_the_offline_ballot(self):
        out = io.StringIO()
        with patch.object(main, "configure", side_effect=AssertionError), \
                patch.object(main, "start", side_effect=AssertionError), \
                redirect_stdout(out):
            self.assertEqual(main.main([]), 0)
        self.assertIn("10/12 YES", out.getvalue())
        self.assertIn("No paper entry", out.getvalue())

    def test_wallet_actions_rejected_before_configuration(self):
        for action in main.WALLET_COMMANDS:
            if action == "disarm":
                continue
            with self.subTest(action=action), \
                    patch.object(main, "configure", side_effect=AssertionError), \
                    redirect_stderr(io.StringIO()) as err, \
                    self.assertRaises(SystemExit) as exc:
                main.main([action])
            self.assertEqual(exc.exception.code, 2)
            self.assertIn("disabled in this public research edition", err.getvalue())
