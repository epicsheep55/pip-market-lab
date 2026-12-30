"""Offline PIP-177 verifier. Each 45-minute public extract runs in its own process."""
import csv
import io
import sys
import zipfile
from collections import Counter
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

BASE = Path(__file__).resolve().parent
LAB = BASE.parents[2]
EARLY = LAB / 'opening_trial'
LATE = LAB / 'pump_trial'
ONCE = False
DAY = int(datetime(2026, 10, 15, tzinfo=UTC).timestamp())


def block_network(event, args):
    if event in ('socket.connect', 'socket.getaddrinfo', 'urllib.Request', 'http.client.connect'):
        raise RuntimeError('Network disabled')


def public_reader(label):
    global ONCE
    assert sys.version_info[:2] == (3, 12) and sys.flags.no_site and sys.flags.isolated
    assert sys.flags.dont_write_bytecode and not ONCE
    assert 'projection' not in sys.modules and 'columns' not in sys.modules
    ONCE = True
    sys.addaudithook(block_network)
    if label == 'opening':
        sys.path.insert(0, str(EARLY))
        import revised
        m = revised.base
        assert m.encode(revised.design()) == (EARLY / 'Design-2.json').read_bytes()
        assert m.p.table.ROWS['d'] == [0]
        begin = DAY + 5*60
        assert m.START == begin and m.END == begin + 45*60
        counts = Counter()
        stream = m.join(m.rows('o',counts), m.rows('d',counts), counts)
        classify = revised.exception
        filters = m.canon
        marks = m.marks
    else:
        assert label == 'late'
        sys.path.insert(0, str(LATE))
        import collect
        import marks
        assert marks.enc(collect.design()) == (LATE / 'Design.json').read_bytes()
        assert collect.past.ROWS['d'] == [21]
        begin = DAY + 23*3600 + 15*60
        assert collect.past.START == begin and collect.past.STOP == begin + 45*60
        counts = Counter()
        stream = collect.past.feed(counts)
        classify = collect.interpret
        filters = collect.past.canon
    # Each close belongs only to the minute starting after that close.
    assert marks.extract(False)['rows'] == 1440
    _, payload = marks.files(False)
    minute = {}
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        data = io.StringIO(archive.read(archive.namelist()[0]).decode('ascii'))
        for i, row in enumerate(csv.reader(data, strict=True)):
            right = DAY + 60*(i+1)
            assert int(row[6])+1 == right*10**6
            if begin <= right < begin+45*60:
                converted = Decimal(row[4]) * 10**6
                assert int(row[8]) > 0 and Decimal(row[5]) > 0 and converted == int(converted) > 0
                minute[right-begin] = int(converted)
    assert len(minute) == 45
    audit = Counter()

    def verified_events():
        previous = -1
        for trade, detail in stream:
            elapsed = trade.ts-begin
            assert 0 <= elapsed < 45*60 and elapsed >= previous
            previous = elapsed
            category = filters(trade, detail)
            audit[category] += 1
            if category != 'kept':
                continue
            assert isinstance(trade.token_2022, bool)
            # These objects remain local and are never serialized.
            yield elapsed, trade, detail, classify(trade, detail)

    return minute, verified_events(), audit
