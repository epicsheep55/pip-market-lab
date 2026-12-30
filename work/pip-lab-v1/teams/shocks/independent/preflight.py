"""Manufactured bars only. No archive access required."""
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from source import Bar, SCALE, archive, decode, digest, hour, need


def reject(callback, text):
    try:
        callback()
    except ValueError as exc:
        need(text in str(exc), f"expected {text}, got {exc}")
    else:
        raise ValueError("failed to reject " + text)


def fixture(t, unit=1_000_000):
    row = [t * 3600 * unit, 2, 3, 1, 2, 80, (t + 1) * 3600 * unit - 1, 170, 10, 70, 150, 0]
    return list(map(str, row))


def run():
    start = hour("2025-01")
    unit = 1_000_000
    original = fixture(start, unit)
    need(decode(",".join(original), start, unit) ==
         Bar(2 * SCALE, 3 * SCALE, SCALE, 2 * SCALE, 170 * SCALE, 10, 150 * SCALE), "valid row")
    need(decode(",".join(fixture(start - 1, 1000)), start - 1, 1000).count == 10, "legacy scale")
    bad_rows = [
        ({0: "0"}, "UTC hour"), ({6: "0"}, "UTC hour"),
        ({3: "0"}, "invalid candle"), ({4: "4"}, "invalid candle"),
        ({2: "NaN"}, "CSV"), ({2: "-1"}, "CSV"),
        ({3: "1.000000001"}, "unrepresentable"), ({5: "0"}, "invalid candle"),
        ({8: "0"}, "invalid candle"), ({7: "500"}, "quote volume"),
        ({9: "80.1"}, "buyer share"), ({10: "170.1"}, "buyer share"),
        ({9: "79", 10: "159"}, "split volume"), ({9: "40", 10: "130"}, "split volume"),
    ]
    for changes, error in bad_rows:
        updated = original.copy()
        for key, value in changes.items():
            updated[key] = value
        reject(lambda: decode(",".join(updated), start, unit), error)
    name = "XYZUSDT-1h-2025-01.zip"
    def pair(lines, member=name[:-4] + ".csv"):
        output = BytesIO()
        with ZipFile(output, "w") as zip_file:
            zip_file.writestr(member, "\n".join(",".join(line) for line in lines) + "\n")
        data = output.getvalue()
        checksum = digest(data)
        return (data, (checksum + "  " + name + "\n").encode(), name, start, 2, unit, checksum)
    good = pair([original, fixture(start + 1)])
    need(len(archive(*good)) == 2, "two hour fixture")
    reject(lambda: archive(*pair([original])), "missing or extra")
    reject(lambda: archive(*pair([original, original])), "UTC hour")
    reject(lambda: archive(*pair([fixture(start + 1), original])), "UTC hour")
    reject(lambda: archive(*pair([original, fixture(start + 1)], "../x.csv")), "unexpected ZIP")
    reject(lambda: archive(good[0], b"not a checksum", *good[2:]), "checksum")
    reject(lambda: archive(good[0] + b"x", *good[1:]), "checksum")
    return dict(valid=3, rejected=len(bad_rows) + 6)


if __name__ == "__main__":
    need(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and
         sys.version_info[:2] == (3, 12), "use Python 3.12 -I -S -B")
    print(run())
