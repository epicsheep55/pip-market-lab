"""Local table reader and independent consistency test. Retains no raw observations."""
from html.parser import HTMLParser
from pathlib import Path
from decimal import Decimal as D
import re
import csv
import io
import hashlib
import json


class Table(HTMLParser):
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.buffer = None

    def finish_cell(self):
        if self.buffer is not None and self.row is not None:
            self.row.append("".join(self.buffer))
        self.buffer = None

    def finish_row(self):
        self.finish_cell()
        if self.row:
            self.rows.append(self.row)
        self.row = None

    def handle_starttag(self, tag, attributes):
        if tag == "tr":
            self.finish_row()
            self.row = []
        if tag in {"td", "th"}:
            self.finish_cell()
            self.buffer = []

    def handle_endtag(self, tag):
        if tag == "tr":
            self.finish_row()
        if tag in {"td", "th"}:
            self.finish_cell()

    def handle_data(self, data):
        if self.buffer is not None:
            self.buffer.append(data)


def local_rows(path):
    raw = Path(path).read_bytes()
    try:
        content = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        content = raw.decode("cp1252")
    if re.search(r"<tr\b", content, re.I):
        parser = Table()
        parser.feed(content)
        parser.finish_row()
        return parser.rows
    return list(csv.reader(io.StringIO(content), delimiter="\t" if "\t" in content[:500] else ","))


def decimal_interval(text):
    token = re.sub(r"\s+", "", text).replace("−", "-")
    if token.startswith("(") and token.endswith(")"):
        token = "-" + token[1:-1]
    factor = D(100 if token.endswith("%") else 1)
    parsed = D(token.rstrip("%"))
    if not parsed.is_finite():
        raise ValueError("unusable rate")
    return parsed / factor, D(1).scaleb(parsed.as_tuple().exponent) / (2 * factor)


def audit_rate(nominal, inflation, real):
    n, en = decimal_interval(nominal)
    i, ei = decimal_interval(inflation)
    r, er = decimal_interval(real)
    assert n - en > -1 and i - ei > -1 and r - er > -1
    low = (1 + n - en) / (1 + i + ei) - 1
    high = (1 + n + en) / (1 + i - ei) - 1
    return low <= r + er and high >= r - er, abs((n - i) / (1 + i) - r)


def read_checked():
    base = Path(__file__).resolve().parents[1]
    receipt = json.loads((base / "Source.json").read_text(encoding="utf-8-sig"))
    path = base / "private" / "histret.html"
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    assert digest == receipt["sha256"] == "502ce80f847e9aeb1a8cff859d4baa3adcd7fe724490d724272fd332e8d8513d"
    assert path.stat().st_size == receipt["bytes"]
    rows = local_rows(path)
    headers, = [[re.sub(r"\s+", " ", c).strip() for c in row] for row in rows
                if row[0].strip().lower() == "year"]
    assert headers[17:] == ["Inflation Rate", "S&P 500 (includes dividends)2", "3-month T. Bill (Real)",
                             "!0-year T.Bonds", "Baa Corp Bonds", "Real Estate3", "Gold"]
    dated = [row for row in rows if re.fullmatch(r"[0-9]{4}", row[0].strip())]
    assert [int(row[0].strip()) for row in dated] == list(range(1928, 2024))
    assert all(len(row) == 24 for row in dated)
    previous = [(D(100), D(0))] * 6
    observations = {}
    errors = []
    checked = 0
    for row in dated:
        for j in [1, 2, 3, 4, 5, 6, 17, 18, 19, 20, 21, 22, 23]:
            assert decimal_interval(row[j])[1] == D(".00005")
            checked += 1
        inf, eps_i = decimal_interval(row[17])
        low, high = inf - eps_i, inf + eps_i
        values = []
        for k in range(1, 7):
            valid, gap = audit_rate(row[k], row[17], row[17 + k])
            assert valid
            errors.append(gap * 10_000)
            n, dn = decimal_interval(row[k])
            r, dr = decimal_interval(row[17 + k])
            b, db = decimal_interval(re.sub(r"[$,\s]+", "", row[k + 6]))
            a, da = previous[k - 1]
            previous[k - 1] = b, db
            # Each displayed nominal return must be feasible given both rounded balances.
            minimum = max(1 + n - dn, (b - db) / (a + da))
            maximum = min(1 + n + dn, (b + db) / (a - da))
            assert minimum <= maximum
            # One inflation interval must be compatible with all six same-year returns.
            low = max(low, minimum / (1 + r + dr) - 1)
            high = min(high, maximum / (1 + r - dr) - 1)
            assert low <= high
            values.append(r)
        observations[int(row[0])] = (tuple(values), inf)
    checks = dict(source_sha256=digest, complete_years=len(dated), percentage_fields=checked,
                  nominal_balance_pair_checks=len(errors), nominal_real_pair_checks=len(errors),
                  shared_inflation_years=len(dated), largest_recomputed_gap_bp=float(max(errors)))
    return observations, checks


if __name__ == "__main__":
    assert audit_rate("10.00%", "5.00%", "4.76%")[0]
    assert not audit_rate("10.00%", "5.00%", "5.00%")[0]
    assert audit_rate("(10%)", "0.00%", "-10%")[0]
    assert decimal_interval(" \u00a0−0.52 %") == (D("-.0052"), D(".00005"))
    parser = Table()
    parser.feed("<table><tr><td>1928</td><td><span>-5.</span>50%</td><td></td></tr></table>")
    assert parser.rows == [["1928", "-5.50%", ""]]
    print("Synthetic interval and HTML parser tests passed.")
    print(read_checked()[1])
