"""Run from the workspace with Python 3.12 and -B. No archive writes."""
import hashlib
import io
import unittest
import zipfile
from datetime import UTC, datetime
from unittest.mock import patch

if __package__:
    from . import hourly
else:
    import hourly


class ArchiveValidation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stem = "ETHUSDT-1h-2024-07"
        with zipfile.ZipFile(hourly.ARCHIVE / (cls.stem + ".zip")) as z:
            cls.lines = z.read(cls.stem + ".csv").decode("ascii").splitlines()

    def parse_modified(self, rows=None, member=None, digest=None, name=None):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr(member or self.stem + ".csv", "\n".join(rows or self.lines))
        raw = buffer.getvalue()
        sha = digest or hashlib.sha256(raw).hexdigest()
        sidecar = (sha + "  " + (name or self.stem + ".zip")).encode("ascii")
        return hourly._month("ETHUSDT", 2024, 7, raw, sidecar)

    def test_live_snapshot(self):
        data = hourly.load()
        self.assertEqual(tuple(data), hourly.SYMBOLS)
        self.assertEqual(len(data), 6)
        for rows in data.values():
            self.assertEqual(len(rows), 18_264)
            self.assertEqual(rows[0].ts, 1719792000)
            self.assertEqual(rows[-1].ts, 1785538800)
            change = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp())
            pos = (change - rows[0].ts) // 3600
            self.assertEqual(rows[pos-1].ts + 3600, change)
            self.assertEqual(rows[pos].ts, change)
        self.assertEqual(data["ETHUSDT"][0], hourly.Bar(
            1719792000, 3438.16, 3445.41, 3432.55, 3443.02, 6813.9913, 23436566.789438))

    def test_names_and_checksum(self):
        for kwargs in ({"digest": "0" * 64}, {"name": "wrong.zip"}, {"member": "wrong.csv"}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                self.parse_modified(**kwargs)

    def test_manifest_locked_even_if_sidecars_change(self):
        with patch.object(hourly, "_read", return_value=({}, {"sha256": {}})):
            with self.assertRaisesRegex(ValueError, "manifest"):
                hourly.load()

    def test_omission_duplicate_and_truncation(self):
        for rows in (self.lines[1:], self.lines[:1] + self.lines, self.lines[:-1]):
            with self.subTest(length=len(rows)), self.assertRaises(ValueError):
                self.parse_modified(rows=rows)

    def test_invalid_hour(self):
        bad = ((0, "1719792000000000", "timestamp"), (6, "1719795600000", "timestamp"),
               (1, "NaN", "fields"), (3, "99999", "OHLC"), (5, "0", "inactive"),
               (7, "0", "inactive"), (8, "0", "inactive"), (7, "1", "volume"),
               (9, "99999", "volume"), (10, "99999999", "volume"))
        for index, replacement, message in bad:
            fields = self.lines[0].split(",")
            fields[index] = replacement
            rows = [",".join(fields)] + self.lines[1:]
            with self.subTest(index=index), self.assertRaisesRegex(ValueError, message):
                self.parse_modified(rows=rows)


if __name__ == "__main__":
    unittest.main(verbosity=2)
