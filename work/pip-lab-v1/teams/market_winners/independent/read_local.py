"""PIP-291 reviewer. Inputs stay local and are never written to reports."""
from __future__ import annotations
import csv
import hashlib
import io
import json
import re
from decimal import Decimal as D, getcontext, InvalidOperation
from pathlib import Path
from zipfile import ZipFile

getcontext().prec = 44
HERE = Path(__file__).resolve().parent
TEAM = HERE.parent


def digest(binary):
    return hashlib.sha256(binary).hexdigest()


def check(test, msg):
    if not test:
        raise ValueError(msg)


def archive_bytes(path, expected_zip, expected_csv):
    data = Path(path).read_bytes()
    check(digest(data) == expected_zip, 'Different archive')
    with ZipFile(io.BytesIO(data)) as z:
        name, = z.namelist()
        check(name.lower().endswith('.csv'), 'Expected a CSV')
        payload = z.read(name)
    check(digest(payload) == expected_csv, 'Different member')
    return payload.decode('utf-8-sig')


def seq(date):
    year, month = divmod(int(date), 100)
    check(1 <= month <= 12 and 1900 <= year < 2100, 'Malformed month')
    return 12 * year + month - 1


def label(month):
    y, m = divmod(month, 12)
    return f'{y:04d}-{m + 1:02d}'


def matrix(source, heading, kind, begin, until):
    """Identify a heading explicitly. Read exactly ten columns in date order."""
    text = [s.strip() for s in source.splitlines() if s.strip()]
    hits = [i for i, line in enumerate(text) if re.fullmatch(heading, line, re.I)]
    check(len(hits) == 1, 'Missing or ambiguous heading')
    i = hits[0] + 1
    header = [s.strip().lower() for s in next(csv.reader([text[i]]))]
    check(len(header) == 11 and header[0] == '', 'Bad column count')
    check(header[1].startswith('lo') and header[10].startswith('hi'), 'Bad order')
    for j in range(2, 10):
        check(re.findall('[0-9]+', header[j]) == [str(j)], 'Decile order changed')
    dates = {}
    for line in text[i+1:]:
        if not re.match(r'^\d{6}\s*,', line):
            break
        cols = next(csv.reader([line]))
        key = seq(cols[0])
        if key > until:
            break
        check(key == begin + len(dates), 'Bad chronology')
        check(len(cols) == 11, 'Not ten entries')
        try:
            row = tuple(D(x.strip()) for x in cols[1:])
        except InvalidOperation as e:
            raise ValueError('Bad field') from e
        for x in row:
            check(x.is_finite() and x not in (D('-99.99'), D('-999')), 'Missing value')
            if kind == 'return':
                check(x > -100, 'Nonpositive factor')
            elif kind == 'count':
                check(x > 0 and x == int(x), 'Bad count')
            elif kind == 'size':
                check(x > 0, 'Unknown size')
            else:
                raise ValueError('Unspecified values')
        dates[key] = row
    check(len(dates) == until - begin + 1, 'Incomplete interval')
    return dates


def test_matrix():
    labels = ',Lo Prior,' + ','.join('Prior ' + str(j) for j in range(2, 10)) + ',Hi Prior'
    row = ','.join(str(j) for j in range(1, 11))
    fixture = f'Start\n{labels}\n201912,{row}\n202001,{row}\n'
    args = ('Start', 'return', seq('201912'), seq('202001'))
    assert label(seq('201912') + 1) == '2020-01'
    assert matrix(fixture, *args)[seq('202001')][-1] == 10
    invalid = [
        fixture.replace('201912', '201911'), fixture.replace('202001', '201912'),
        fixture.replace('202001', '201913'), fixture.replace('Prior 8', 'Prior 7'),
        fixture.replace('Hi Prior', 'Lo Prior'), fixture.split('202001')[0],
        fixture.replace('201912,1,', '201912,'), fixture + fixture,
    ]
    for val in ['', '-999', '-99.99', 'NaN', 'Inf', '-100']:
        invalid.append(fixture.replace('201912,1,', f'201912,{val},'))
    for bad in invalid:
        try:
            matrix(bad, *args)
        except ValueError:
            continue
        raise AssertionError('Accepted bad matrix')
    return {'accepted': 1, 'rejected': len(invalid)}
