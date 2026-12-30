"""PIP-253. Retrospective 2015 signal check after reading the published ranking."""
import hashlib
import json
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import coverage as panel


def check():
    selected = ['NFLX', 'AMZN', 'NVDA', 'GOOGL']
    assert set(selected) <= set(panel.COMPANIES)
    assert hashlib.sha256((panel.BASE / 'Daily.parquet').read_bytes()).hexdigest() == panel.SHA
    expected = [d for d in panel.source.session_set() if '2014-12-31' <= d <= '2015-12-31']
    con, table = panel.source.open_file()
    try:
        assert 'ATVI' not in table.columns
        rows = table.project(','.join(['"Date"'] + selected)).filter(
            '"Date" BETWEEN DATE \'2014-12-31\' AND DATE \'2015-12-31\'').order('"Date"').fetchall()
    finally:
        con.close()
    assert [row[0].date().isoformat() for row in rows] == expected
    assert len(expected) == 253
    assert all(math.isfinite(v) and v > 0 for row in rows for v in row[1:])
    pct = {name: 100 * (rows[-1][i] / rows[0][i] - 1) for i, name in enumerate(selected, 1)}
    assert min(pct['NFLX'], pct['AMZN']) > max(pct['NVDA'], pct['GOOGL'])
    return dict(purpose='retrospective signal check on four stocks only',
                from_session=expected[0], through_session=expected[-1], sessions=len(expected),
                percent={n: round(v, 3) for n, v in pct.items()}, missing_archive_symbol='ATVI',
                script_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                archive_sha256=panel.SHA)


if __name__ == '__main__':
    print(json.dumps(check(), indent=2, sort_keys=True))
