"""Synthetic, local-only social credential setup and scanner handoff."""
from __future__ import annotations

import io
import os
import tempfile
import unittest
import warnings
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from data import social_access as access
from data.local_access import _dpapi as _windows_dpapi


_TOKEN = "123456:" + "A" * 35
_WEIR = "weir_test_" + "b" * 32
_IDS = "-100123456789, -100987654321"
_PUBLIC = {"mode": "telegram-public-v1", "access": _TOKEN, "groups": ""}
_GROUPS = {"mode": "telegram-consent-v1", "access": _TOKEN, "groups": _IDS}
_FREE = {"mode": "weir-free-v1", "access": _WEIR, "groups": ""}


class AccessTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="pip-social-")))
        # Replace this module's whole OS reference, never import host credentials.
        self.env = {"LOCALAPPDATA": str(self.base)}
        self.host = SimpleNamespace(name="nt", environ=self.env)
        self.enterContext(patch.object(access, "os", self.host))
        self.enterContext(patch.object(access, "_managed", {}))
        self.protected = {}
        self.crypt = self.enterContext(patch.object(access, "_dpapi", side_effect=self._protect))

    def _protect(self, value, *, decrypt=False):
        if decrypt:
            return self.protected[value]
        sealed = b"test-only-" + str(len(self.protected)).encode()
        self.protected[sealed] = value
        return sealed

    def _play(self, *answers, expected=0):
        output = io.StringIO()
        with patch.object(access, "_ask", side_effect=answers) as ask, \
                redirect_stdout(output), redirect_stderr(output):
            code = access.setup_console()
        self.assertEqual(code, expected)
        self.assertEqual(ask.call_count, len(answers))
        text = output.getvalue()
        for secret in (_TOKEN, _WEIR, _IDS, str(self.base)):
            self.assertNotIn(secret, text)
        return text

    def test_default_off_cancel_no_artifacts(self):
        for seq in (("",), ("X",), ("1", "", ""), ("1", _TOKEN, "", "X"),
                    ("2", "NO", "X"), ("2", "CONSENT", "", "X"),
                    ("3", "paid", "X"), ("3", "FREE", _WEIR, "cancel", "X"),
                    ("4", "", "X"), ("5", "NO", "X"), (KeyboardInterrupt(),)):
            self._play(*seq)
            access.refresh_social_access()
        self.assertFalse(list(self.base.iterdir()))
        self.assertEqual(list(self.env), ["LOCALAPPDATA"])
        self.crypt.assert_not_called()

    def test_public_only_and_group_opt_in_then_downgrade_and_revoke(self):
        self._play("1", _TOKEN, "SAVE", "X")
        location = self.base / "PipMarketLabSocial" / "telegram.dpapi"
        self.assertEqual(access._file("telegram"), location)
        self.assertNotIn(_TOKEN.encode(), location.read_bytes())
        self.assertNotIn("TELEGRAM_BOT_TOKEN", self.env)
        access.refresh_social_access()
        public = {"LOCALAPPDATA": str(self.base), "ENABLE_TELEGRAM_PUBLIC": "true",
                  "TELEGRAM_BOT_TOKEN": _TOKEN}
        self.assertEqual(self.env, public)
        self._play("2", "CONSENT", _IDS, _TOKEN, "SAVE", "X")
        access.refresh_social_access()
        self.assertEqual(self.env, {**public, "ENABLE_TELEGRAM_BOT": "true",
                                    "TELEGRAM_CONSENT_CONFIRMED": "true",
                                    "TELEGRAM_CHAT_IDS": _IDS.replace(" ", "")})
        self._play("1", _TOKEN, "SAVE", "X")
        access.refresh_social_access()
        self.assertEqual(self.env, public)
        self._play("4", "REMOVE", "X")
        access.refresh_social_access()
        self.assertEqual(list(self.env), ["LOCALAPPDATA"])
        self.assertFalse(location.exists())

    def test_weir_and_telegram_independent_and_rotation(self):
        self._play("1", _TOKEN, "SAVE", "3", "FREE", _WEIR, "SAVE", "")
        access.refresh_social_access()
        self.assertEqual(self.env["ENABLE_WEIR"], "true")
        self.assertEqual(self.env["WEIR_API_KEY"], _WEIR)
        self.assertEqual(self.env["TELEGRAM_BOT_TOKEN"], _TOKEN)
        self.assertNotIn("ENABLE_X_SOCIAL", self.env)
        self.assertNotIn("X_BEARER_TOKEN", self.env)
        live_format = _WEIR.replace("_test_", "_live_")
        access._save("weir", {**_FREE, "access": live_format})
        access.refresh_social_access()
        self.assertEqual(self.env["WEIR_API_KEY"], live_format)
        self._play("5", "REMOVE", "")
        access.refresh_social_access()
        self.assertNotIn("ENABLE_WEIR", self.env)
        self.assertNotIn("WEIR_API_KEY", self.env)
        self.assertEqual(self.env["TELEGRAM_BOT_TOKEN"], _TOKEN)

    def test_malformed_settings_or_unexpected_credentials_never_replace_good_copy(self):
        access._save("telegram", _PUBLIC)
        invalid = ("", "0", "123456", "-1, -1", "-2,-3,-4,-5,-6,-7",
                   "-4503599627370496", "-100, @handle", "-1\n-2", "-02", "-4,")
        for ids in invalid:
            with self.assertRaises(ValueError):
                access._save("telegram", {**_GROUPS, "groups": ids})
        for value in (_TOKEN + "/getMe", "4503599627370496:" + "a" * 36, _WEIR,
                      "A" * 88, "word " * 24, "\x00", "{" + "0" * 44 + "}"):
            with self.assertRaises(ValueError):
                access._save("telegram", {**_PUBLIC, "access": value})
        for value in (_TOKEN, "A" * 88, "weir_live_", _WEIR + "?", "key with spaces"):
            with self.assertRaises(ValueError):
                access._save("weir", {**_FREE, "access": value})
        for invalid_record in (_PUBLIC, {**_FREE, "groups": _IDS},
                               {**_FREE, "arbitrary": True}, {**_FREE, "groups": False}):
            with self.assertRaises(ValueError):
                access._save("weir", invalid_record)
        self.assertEqual(access._read("telegram")["TELEGRAM_BOT_TOKEN"], _TOKEN)
        self.assertFalse(access._file("weir").exists())

    def test_one_conflicting_source_disables_only_its_own_provider(self):
        access._save("telegram", _GROUPS)
        access._save("weir", _FREE)
        for key, disabled, keep in (("ENABLE_X_EXPORT", "WEIR_API_KEY", "TELEGRAM_BOT_TOKEN"),
                                    ("ENABLE_X_SOCIAL", "WEIR_API_KEY", "TELEGRAM_BOT_TOKEN"),
                                    ("ENABLE_TELEGRAM_EXPORT", "TELEGRAM_BOT_TOKEN", "WEIR_API_KEY")):
            access.refresh_social_access()
            self.assertIn(disabled, self.env)
            self.env[key] = " TRUE "
            access.refresh_social_access()
            self.assertNotIn(disabled, self.env)
            self.assertIn(keep, self.env)
            self.assertEqual(self.env.pop(key), " TRUE ")
            access.refresh_social_access()
            self.assertIn(disabled, self.env)

    def test_explicit_controls_preserved_even_when_removed_or_corrupt(self):
        access._save("telegram", _GROUPS)
        access._save("weir", _FREE)
        env = {"ENABLE_TELEGRAM_PUBLIC": "false", "ENABLE_WEIR": "false",
               "LOCALAPPDATA": str(self.base)}
        self.env.update(env)
        self.crypt.reset_mock()
        access.refresh_social_access()
        self.crypt.assert_not_called()
        self.assertEqual(self.env, env)
        del self.env["ENABLE_WEIR"], self.env["ENABLE_TELEGRAM_PUBLIC"]
        access.refresh_social_access()
        self.env["TELEGRAM_BOT_TOKEN"] = "explicit-bot"
        self.env["WEIR_API_KEY"] = "explicit-weir"
        access.refresh_social_access()
        self._play("4", "REMOVE", "5", "REMOVE", "X")
        access.refresh_social_access()
        self.assertEqual(self.env, {"LOCALAPPDATA": str(self.base),
                                    "TELEGRAM_BOT_TOKEN": "explicit-bot",
                                    "WEIR_API_KEY": "explicit-weir"})

    def test_bad_file_stops_managed_requests_and_cannot_cross_providers(self):
        access._save("telegram", _GROUPS)
        access._save("weir", _FREE)
        access.refresh_social_access()
        f = access._file("telegram")
        f.write_bytes(access._file("weir").read_bytes())
        access.refresh_social_access()
        self.assertNotIn("TELEGRAM_BOT_TOKEN", self.env)
        self.assertEqual(self.env["WEIR_API_KEY"], _WEIR)
        access._file("weir").write_bytes(b"corrupt")
        access.refresh_social_access()
        self.assertEqual(list(self.env), ["LOCALAPPDATA"])
        for blob in (b"", b"x" * (access._MAX_BLOB + 1), self._protect(b"not-json"),
                     self._protect(b'{"k":"x","k":"x"}')):
            f.write_bytes(blob)
            access.refresh_social_access()
            self.assertEqual(list(self.env), ["LOCALAPPDATA"])

    def test_no_unprotected_store_or_echo_when_dpapi_fails(self):
        self.crypt.side_effect = OSError("example " + _TOKEN)
        self._play("1", _TOKEN, "SAVE", expected=1)
        self.assertFalse(list(self.base.iterdir()))
        self.crypt.side_effect = lambda *a, **kw: b"broken"
        self._play("3", "FREE", _WEIR, "SAVE", expected=1)
        self.assertFalse(list(self.base.iterdir()))

    @unittest.skipUnless(os.name == "nt", "Windows current-user protection")
    def test_windows_protection_roundtrip_on_synthetic_temp_files(self):
        with patch.object(access, "_dpapi", _windows_dpapi):
            access._save("telegram", _GROUPS)
            access._save("weir", _FREE)
            for name, secret in (("telegram", _TOKEN), ("weir", _WEIR)):
                raw = access._file(name).read_bytes()
                self.assertNotIn(secret.encode(), raw)
                self.assertNotIn(_IDS.encode(), raw)
            access.refresh_social_access()
            self.assertEqual(self.env["TELEGRAM_BOT_TOKEN"], _TOKEN)
            self.assertEqual(self.env["WEIR_API_KEY"], _WEIR)
            self._play("4", "REMOVE", "5", "REMOVE", "X")
            access.refresh_social_access()
            self.assertEqual(list(self.env), ["LOCALAPPDATA"])
            # Only the inert Windows file lock may survive both disconnects.
            saved = list((self.base / "PipMarketLabSocial").iterdir())
            self.assertEqual([f.name for f in saved], ["telegram.setup.lock"])
            self.assertEqual(saved[0].read_bytes(), b"0")

    def test_hidden_input_required_and_redirects_rejected(self):
        screen = SimpleNamespace(isatty=lambda: True)
        other = SimpleNamespace(isatty=lambda: False)
        fake = SimpleNamespace(stdin=screen, __stdin__=screen, stdout=screen, stderr=screen)
        with patch.object(access, "sys", fake), patch.object(access.getpass, "getpass") as hidden:
            hidden.return_value = "X"
            self.assertEqual(access._ask("Private field"), "X")
            fake.stdout = other
            with self.assertRaises(ValueError):
                access._ask("Private field")
            fake.stdout, fake.__stdin__ = screen, other
            with self.assertRaises(ValueError):
                access._ask("Private field")
            self.assertEqual(hidden.call_count, 1)
            fake.__stdin__ = screen
            hidden.side_effect = lambda *_: warnings.warn("no echo",
                                                          access.getpass.GetPassWarning)
            with self.assertRaises(access.getpass.GetPassWarning):
                access._ask("Private field")
        self.host.name = "posix"
        self._play(expected=1)
        access.refresh_social_access()
        self.crypt.assert_not_called()

    def test_only_local_dedicated_folder_and_no_paths_from_inputs(self):
        self.env["LOCALAPPDATA"] = "../outside"
        with self.assertRaises(ValueError):
            access._save("telegram", _PUBLIC)
        self.env["LOCALAPPDATA"] = str(self.base)
        with self.assertRaises(ValueError):
            access._file("../unrelated")
        self.assertFalse(list(self.base.iterdir()))

    def test_launcher_uses_just_the_private_module(self):
        launcher = (Path(__file__).resolve().parents[1] / "Connect Social.cmd").read_text("ascii")
        self.assertIn("-m data.social_access", launcher)
        self.assertIn("DisableDelayedExpansion", launcher)
        for unsafe in ("%*", "main.py", "Pip.cmd", "WEIR_API_KEY", "TELEGRAM_BOT_TOKEN"):
            self.assertNotIn(unsafe, launcher)


if __name__ == "__main__":
    unittest.main()
