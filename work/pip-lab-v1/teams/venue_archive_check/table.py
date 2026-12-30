"""Compare plain ASCII price records to independently rendered CSV bytes."""
import csv
import hashlib
import io
from itertools import zip_longest


def compare(data: bytes, columns: tuple[str, ...], entries, newline: str) -> dict:
    if newline not in ("\n", "\r\n"):
        raise ValueError("unknown record separator")
    source = csv.reader(io.StringIO(data.decode("ascii"), newline=""), strict=True)
    if tuple(next(source, ())) != columns:
        raise ValueError("changed CSV header")

    output = io.BytesIO()

    def write(row):
        if len(row) != len(columns):
            raise ValueError("wrong field count in reconstructed record")
        if any(set(cell).intersection('",\r\n') for cell in row):
            raise ValueError("non-plain field in reconstructed record")
        output.write((",".join(row) + newline).encode("ascii"))

    write(columns)
    n = 0
    for n, (published, independent) in enumerate(zip_longest(source, entries), start=1):
        if published is None:
            raise ValueError(f"missing CSV record {n}")
        if independent is None:
            raise ValueError(f"extra CSV record {n}")
        expected = tuple(independent)
        if len(published) != len(columns):
            raise ValueError(f"wrong field count in CSV record {n}")
        if tuple(published) != expected:
            changed = [col for col, a, b in zip(columns, published, expected) if a != b]
            raise ValueError(f"CSV record {n} differs in {', '.join(changed)}")
        write(expected)
    rebuilt = output.getvalue()
    if rebuilt != data:
        raise ValueError("CSV byte mismatch in quoting or line endings")
    return {"n_records": n, "n_bytes": len(rebuilt),
            "sha256": hashlib.sha256(rebuilt).hexdigest()}
