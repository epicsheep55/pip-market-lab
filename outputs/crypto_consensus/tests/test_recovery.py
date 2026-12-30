"""Only a public all-zero BIP-39 test vector. No window, network or new key."""
from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from mnemonic import Mnemonic
from live import recovery as rec, vault


class IndependentBackupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.phrase = Mnemonic("english").to_mnemonic(bytes(32))
        cls.public = "3Cy3YNTFywCmxoxt8n7UH6hg6dLo5uACowX3CFceaSnx"

    def test_first_solana_account_matches_independent_public_vector(self):
        self.assertEqual(rec.PATH, "m/44'/501'/0'/0'")
        self.assertEqual(str(rec._derive(self.phrase).pubkey()), self.public)
        with self.assertRaises(ValueError):
            rec._derive(self.phrase.split()[0] * 24)

    def test_four_separate_words_are_required(self):
        words = [f"dummy{i}" for i in range(24)]
        checks = [0, 4, 20, 23]
        answers = [words[i].upper() for i in checks]
        self.assertTrue(rec._answers_match(words, checks, answers))
        for wrong in (answers[:-1], answers[::-1], [""] * 4, [None] * 4, ["é"] * 4):
            self.assertFalse(rec._answers_match(words, checks, wrong))
        for indexes in ([1, 1, 1, 1], [-1, 0, 1, 2], [1, 2, 3, 24], [1], []):
            self.assertFalse(rec._answers_match(words, indexes, answers))

    def test_checked_phrase_only_used_for_local_derivation(self):
        capture = io.StringIO()
        with patch.object(Mnemonic, "generate", return_value=self.phrase) as generator, \
             patch.object(rec, "_show", return_value=True) as display, \
             redirect_stdout(capture), redirect_stderr(capture):
            pair = rec.create_signer()
        self.assertEqual(str(pair.pubkey()), self.public)
        self.assertEqual(capture.getvalue(), "")
        self.assertEqual(display.call_count, 1)
        generator.assert_called_once_with(strength=256)
        data = vault._seal(pair, b"predictable test vector only")
        self.assertFalse(self.phrase.encode() in data)
        self.assertEqual(str(vault._open(data, b"predictable test vector only").pubkey()), self.public)

    def test_cancelled_screen_and_gui_error_leave_no_recoverable_wallet(self):
        with tempfile.TemporaryDirectory() as temp:
            dest, backup = Path(temp)/"main", Path(temp)/"backup"/"wallet.json"
            for effect in (lambda _: False, RuntimeError(self.phrase)):
                capture = io.StringIO()
                with patch.object(Mnemonic, "generate", return_value=self.phrase), \
                     patch.object(vault, "_terminal"), patch.object(vault, "_backup_file", return_value=backup), \
                     patch.object(vault, "_new_password", return_value=b"fixture"), \
                     patch.object(rec, "_show", side_effect=effect), patch.object(rec, "_derive") as derive, \
                     redirect_stdout(capture), redirect_stderr(capture), self.assertRaises(vault.VaultError) as error:
                    vault.setup(dest)
                derive.assert_not_called()
                self.assertNotIn(self.public, capture.getvalue())
                self.assertFalse(self.phrase in str(error.exception) + capture.getvalue())
                self.assertFalse(backup.exists() or (dest / "wallet.json").exists())

    def test_open_backup_does_not_display_or_generate_words(self):
        pair = rec._derive(self.phrase)
        data = vault._seal(pair, b"test-only password")
        with patch.object(Mnemonic, "generate") as generate, patch.object(rec, "_show") as display:
            self.assertEqual(str(vault._open(data, b"test-only password").pubkey()), self.public)
            display.assert_not_called()
            generate.assert_not_called()
