"""Independent local reader for the French Library's total-return industry file.

Never save or print raw observations. Fail on missing months or sentinel codes.
"""
import csv
import hashlib
import io
import re
import zipfile
from decimal import Decimal
from pathlib import Path


HERE = Path(__file__).resolve().parent


def monthly_rows(lines):
    marks = [i for i, line in enumerate(lines) if re.fullmatch(
        r"average\s+value\s+weighted\s+returns\s*[-]+\s*monthly", line.strip(), flags=re.I)]
    if len(marks) != 1:
        raise ValueError("Expected one monthly value-weighted table")
    rows = csv.reader(lines[marks[0]+1:])
    labels = tuple(s.strip() for s in next(rows))
    if len(labels) != 13 or labels[0] or len(set(labels)) != 13:
        raise ValueError("Expected 12 distinct industries plus blank key")
    calendar, data = [], []
    for row in rows:
        if not any(s.strip() for s in row):
            break
        if len(row) != len(labels) or not re.fullmatch(r"[0-9]{6}", row[0].strip()):
            raise ValueError("Unexpected monthly row layout")
        y, m = divmod(int(row[0]), 100)
        if not 1 <= m <= 12 or 12*y + m != 12*1926 + 7 + len(calendar):
            raise ValueError("Missing, duplicate or unordered month")
        factors = []
        for s in row[1:]:
            if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", s.strip()):
                raise ValueError("Invalid or absent observation")
            pct = Decimal(s.strip())
            if pct in (Decimal('-99.99'), Decimal('-999')) or pct <= -100:
                raise ValueError("Missing observation or total wipeout")
            factors.append(1 + pct/100)
        calendar.append(100*y + m)
        data.append(tuple(factors))
    if not calendar:
        raise ValueError("Empty monthly table")
    return labels[1:], calendar, data


def library(file):
    content = Path(file).read_bytes()
    if len(content) > 2_000_000:
        raise ValueError("Expected small archive")
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        info, = archive.infolist()
        if not re.fullmatch(r"12_industry_portfolios\.csv", info.filename, re.I) or info.file_size > 8_000_000:
            raise ValueError("Unexpected archive member")
        text = archive.read(info).decode('latin1')
    labels, dates, factors = monthly_rows(text.splitlines())
    receipt = dict(sha256=hashlib.sha256(content).hexdigest(), source_bytes=len(content),
                   first=dates[0], last=dates[-1], months=len(dates), industries=len(labels),
                   checked_returns=len(dates)*len(labels), missing=0)
    return labels, dates, factors, receipt


def fixtures():
    title = "Average Value Weighted Returns -- Monthly"
    labels = "," + ",".join(map(str, range(12)))
    row = "192607" + ",1.5"*12
    assert monthly_rows([title, labels, row])[2][0][0] == Decimal('1.015')
    invalid = [[title.replace('Value', 'Equal'), labels, row], [title, labels, row, row],
               [title, labels, row.replace('192607', '192608')], [title, labels, row[:-4]],
               [title, labels, row.replace('1.5', '-99.99')], [title, labels, row.replace('1.5', '-999')],
               [title, labels, row.replace('1.5', '')]]
    for lines in invalid:
        try:
            monthly_rows(lines)
        except ValueError:
            pass
        else:
            raise AssertionError("Missed an invalid input")
    return 1 + len(invalid)


if __name__ == '__main__':
    print('Reader fixtures passed:', fixtures())
