"""Local-only read of a single pinned archive. Decode only the encountered physical types."""
from hashlib import sha256
from pathlib import Path
import json
import csv

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2]


def need(condition, why):
    if not condition:
        raise ValueError(why)


class Stream:
    def __init__(self, data, start=0):
        self.data = data
        self.pos = start

    def take(self, n):
        p = self.pos
        self.pos += n
        need(0 <= n and self.pos <= len(self.data), "truncated")
        return self.data[p:self.pos]

    def byte(self):
        return self.take(1)[0]

    def number(self, n):
        return int.from_bytes(self.take(n), "little")

    def var(self):
        out = 0
        for i in range(10):
            b = self.byte()
            out |= (b & 127) << (7*i)
            if b < 128:
                return out
        raise ValueError("bad varint")

    def field(self, kind):
        if kind in (1, 2):
            return kind == 1
        if kind == 3:
            return self.byte()
        if kind in (4, 5, 6):
            n = self.var()
            return (n >> 1) ^ -(n & 1)
        if kind == 8:
            return self.take(self.var())
        if kind in (9, 10):
            tag = self.byte()
            n = tag >> 4
            return [self.field(tag & 15) for _ in range(self.var() if n == 15 else n)]
        if kind == 12:
            fields, key = {}, 0
            while (b := self.byte()):
                key = key + (b >> 4) if b >= 16 else self.field(4)
                fields[key] = self.field(b & 15)
            return fields
        raise ValueError("unknown field " + str(kind))


def source():
    data = (LAB / "multi_asset/Daily.parquet").read_bytes()
    need(sha256(data).hexdigest() == "89b199d86a3542607534db22eb39b094eb425f848598274cbc214463e7ec4b3b", "archive changed")
    n = int.from_bytes(data[-8:-4], "little")
    footer = Stream(data, len(data)-8-n)
    meta = footer.field(12)
    need(footer.pos == len(data)-8, "footer size")
    return data, meta


def signed_file(name, digest):
    raw = (LAB / name).read_bytes()
    need(sha256(raw).hexdigest() == digest, "changed " + name)
    return raw.decode("utf8")


def prefix(data, column):
    # Read the leading all-null RLE run of each data page. Only the tiny, uncompressed
    # single-block Zstandard frames encountered here are supported. No price is extracted.
    need((column[1], column[4], column[5]) == (5, 6, 24753), "physical schema")
    position = Stream(data, column[11])
    page = position.field(12)
    need(page[1] == 2 and page[7][2] == 0 and page[7][1] in (0, 1), "dictionary")
    position.take(page[3])
    need(position.pos == column[9], "first page")
    nulls = 0
    for count in (20000, 4753):
        meta = position.field(12)
        need(meta[1] == 0 and meta[5][1] == count and meta[5][3] == 3, "data page")
        body = Stream(position.take(meta[3]))
        need(body.take(5) == bytes.fromhex("28b52ffd20") and body.byte() == meta[2], "frame")
        need(body.number(3) == 8*meta[2]+1 and meta[3] == meta[2]+9, "raw frame")
        levels = Stream(body.take(body.number(4)))
        run = levels.var()
        need(run % 2 == 0 and 0 < run // 2 <= meta[5][5][3] <= count and levels.byte() == 0, "null run")
        nulls += run // 2
        if run // 2 != count:
            break
    need(position.pos == column[11]+column[7], "column end")
    return nulls


def verify():
    signed_file("pulse33/challenge/return/ProxyPlan.md", "0d82a2f7ccd0a98449064304986a85bf9e9875314eaf7910328620156ac23a92")
    data, meta = source()
    # The archived independent reader requires strictly increasing physical dates,
    # before comparing each retained trading session to Adjusted.csv.
    reader = signed_file("teams/daily_verifier/reader.py", "6d1d4845c12c5fbe0c83677993796829f4086f75b2ed770456f7a0b86fb4cd4f")
    need("all(a<b for a,b in zip(indices,indices[1:]))" in reader, "date order")
    old = json.loads(signed_file("teams/daily_verifier/Preliminary.json", "4d181024927e080e34c6371dba3697ea2e56d1c40672aaa318d5fec6fce87c8a"))
    need(old["source_sha256"] == sha256(data).hexdigest() and old["values_matched"] == 69648, "prior evidence")
    need(old["archive"]["archive_rows"] == meta[3] == 24753 and old["missing"] == old["invalid"] == 0, "row count")
    rows = signed_file("multi_asset/Adjusted.csv", old["comparison_sha256"])
    days = [x["Date"] for x in csv.DictReader(rows.splitlines())]
    need(sorted(set(days)) == days and len(days) == 2902, "US calendar")
    span = [d for d in days if "2020-04-30" <= d <= "2021-04-30"]
    later = sum(d > "2021-04-30" for d in days)
    need(len(span) == 253 and span[0] == "2020-04-30" and span[-1] == "2021-04-30" and later == 1308, "window")
    group, = meta[4]
    cols = {c[3][3][0].decode(): c[3] for c in group[1]}
    need(len(cols) == 343 and not {"BIL", "SGOV"}.intersection(cols), "schema")
    result = {}
    for name in ("SPAXX", "VMRXX", "VUSXX"):
        col = cols[name]
        schema, = (field for field in meta[2] if field[4] == name.encode())
        need(schema[3] == 1 and col[12][3] == (24753 if name == "SPAXX" else 24164), "optional column")
        initial = prefix(data, col)
        need(initial == (24753 if name == "SPAXX" else 23936), "null prefix")
        # At least 1,308 rows follow the cutoff. All 253 dates end before any possible value.
        need(meta[3] - initial < later, "no proof of missing coverage")
        result[name] = dict(leading_nulls=initial, observed=0, missing=len(span), adjusted_return=None)
    return dict(baseline=span[0], through=span[-1], sessions=len(span), later_sessions=later, funds=result,
                earned_usd=None, credited_usd=0, orders=0, research_only=True)


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True))
