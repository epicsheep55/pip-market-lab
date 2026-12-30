"""Offline replay and integrity tests. Python 3.12, no packages or network."""
import csv
import hashlib
import json
import re
import subprocess
import sys
from decimal import Decimal as D
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit

HERE = Path(__file__).resolve().parent
HANDOFF = HERE / "Verification.json"
RUN = ["early/check.py", "middle/verify_marks.py", "bank.py", "study.py",
       "attribution.py", "independent/compare.py", "exhibit.py"]


def obj(name):
    return json.loads((HERE / name).read_text(encoding="utf-8-sig"))


def read_rows(name):
    with (HERE / name).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def sha(file):
    return hashlib.sha256(file.read_bytes()).hexdigest()


def local_link(source, href):
    dest = urlsplit(href)
    if dest.scheme:
        assert dest.scheme in {"http", "https"} and dest.hostname
        return False
    if dest.path:
        target = (source.parent / unquote(dest.path)).resolve()
        assert target.is_file(), (source.name, href)
    return True


class Exhibit(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.paragraphs, self.ids, self.anchors, self.labels = [], [], set(), [], []
        self.years, self.modes, self.inputs, self.tables = [], [], [], 0

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        assert tag not in {"script", "iframe", "embed", "object", "img", "link", "form", "base"}
        assert not any(k.startswith("on") for k in a)
        if "id" in a:
            assert a["id"] not in self.ids
            self.ids.add(a["id"])
        if tag == "a":
            href = a["href"]
            self.links.append(href)
            if href.startswith("#"):
                self.anchors.append(href[1:])
        if tag == "input":
            assert a["type"] == "radio" and a["name"] == "rate"
            self.inputs.append((a["id"], "checked" in a))
        if tag == "label":
            self.labels.append(a["for"])
        if tag == "details":
            self.years.append(int(a["data-year"]))
        if tag == "section":
            self.modes.append(a["class"].split()[1])
        if tag == "table":
            self.tables += 1

    def handle_data(self, data):
        self.paragraphs.append(data)


def check_page():
    html = HERE / "Leaders.html"
    doc = Exhibit()
    raw = html.read_text(encoding="utf-8")
    doc.feed(raw)
    doc.close()
    assert set(doc.anchors) <= doc.ids
    assert doc.labels == ["standard", "higher"]
    assert doc.inputs == [("standard", True), ("higher", False)]
    assert doc.years == list(range(2016, 2026)) * 2 and doc.tables == 20
    assert doc.modes == ["vstandard", "vhigher"] * 2
    assert "#standard:checked~.vstandard,#higher:checked~.vhigher{display:block}" in raw
    assert "default-src 'none'" in raw and "url(" not in raw and "@@" not in raw
    local = sum(local_link(html, u) for u in doc.links)
    assert len(doc.links) - local == 96
    for row in read_rows("Register.csv"):
        if row["ticker"]:
            assert row["article"] in doc.links and row["outcome"] in doc.links
    text = "".join(doc.paragraphs)
    assert text.count("No list") == 4
    for row in read_rows("Fresh.csv"):
        for k in ("basket", "index", "without_best"):
            if row[k]:
                assert f"${D(row[k]):,.0f}" in text, (k, row[k])
    extra = 0
    for path in sorted(HERE.rglob("*.md")):
        for dest in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf-8-sig")):
            extra += int(local_link(path, dest))
    return dict(local_links=local + extra, outbound_references_in_exhibit=len(doc.links) - local,
                radio_cost_views=2, annual_panels=len(doc.years), panels_without_a_list=4)


def check_numbers():
    fresh = read_rows("Fresh.csv")
    carry = read_rows("Carry.csv")
    current = obj("Summary.json")
    alternate = obj("independent/Match.json")
    assert current["list_count"] == 8 and current["overlap"] == 14 and current["unique_tickers"] == 34
    assert current["real_orders"] == 0 and current["observed_monthly_cash"] is None
    assert len(fresh) == len(carry) == 20
    for cost in ("standard", "higher"):
        a = current[cost]
        b = alternate["checks_by_cost"][cost]
        assert a["years_priced"] == 8 and a["completed_positions"] == 40 and a["losing_positions"] == 12
        assert len(a["beat_index"]) == 7 and a["hits"] == [] and a["higher_bound_hits"] == []
        assert a["year_gaps"] == [2016, 2023] and a["losing_years"] == [2018, 2022]
        assert a["continuing_annual_gains_at_least_48000"] == [2021]
        assert a["fresh_pairs"]["pairs_ruled_out_even_with_favorable_rounding"] == 9
        assert b["scenarios"]["omit_all_three_questions"]["max_pairs_if_all_gaps_hit"] == 4
        for r in [x for x in carry if x["cost"] == cost]:
            y = int(r["year"])
            if y in (2016, 2023):
                assert not r["basket"] and not r["index"] and not r["open"]
            elif y in (2017, 2024):
                assert D(r["open"]) == D(40000)
            else:
                assert previous == r["open"]
            previous = r["basket"]
    # Rebuild the displayed tables from the data.
    report = (HERE / "README.md").read_text(encoding="utf-8")
    dollars = lambda amount: f"${D(amount):,.0f}" if amount else "Unknown"
    for base, stress in zip(fresh[:10], fresh[10:], strict=True):
        assert base["year"] == stress["year"]
        headings = [base["year"], dollars(base["basket"]), dollars(stress["basket"]),
                    dollars(base["index"]), dollars(base["without_best"]) if base["basket"] else "—"]
        assert "| " + " | ".join(headings) + " |" in report, headings
    for y, label in (("2022", "2017–22"), ("2025", "2024–25")):
        first, other = [r for r in carry if r["year"] == y]
        data = [first["basket"], other["basket"], first["index"], first["without_best"],
                first["goal"], first["cumulative_average"]]
        assert "| " + label + " | " + " | ".join(map(dollars, data)) + " |" in report
    return dict(article_slots=50, annual_outcomes=8, unpriced_years=[2016, 2023],
                independent_fields=alternate["checked_fields"], strategy_orders_submitted=0)


def main():
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise SystemExit("Use unoptimized Python 3.12 with -B -I -S")
    sealing = sys.argv[1:] == ["--seal"]
    assert sealing or len(sys.argv) == 1
    paths = [p for p in HERE.rglob("*") if p.is_file() and p != HANDOFF
             and p.suffix in (".py", ".md", ".csv", ".json", ".template", ".html")]
    hashes = {p.relative_to(HERE).as_posix(): sha(p) for p in paths}
    if not sealing:
        frozen = obj("Verification.json")
        for path, expected in frozen["sha256"].items():
            assert hashes.get(path) == expected, f"Evidence has changed {path}"
    else:
        assert not HANDOFF.exists(), "Keep original verification receipt"
    for name, expected in obj("ScoreLock.json")["sha256"].items():
        assert hashes[name] == expected
    for script in RUN:
        task = HERE / script
        result = subprocess.run([sys.executable, "-B", "-I", "-S", str(task)], cwd=task.parent,
                                capture_output=True, text=True, errors="replace")
        if result.returncode:
            raise RuntimeError(script + " failed\n" + result.stdout + result.stderr)
        print("OK", script)
    report = dict(check_page(), **check_numbers(), python="3.12", tasks=RUN,
                  sha256=hashes if sealing else frozen["sha256"])
    raw = (json.dumps(report, sort_keys=True, indent=2) + "\n").encode()
    if sealing:
        with HANDOFF.open("xb") as out:
            out.write(raw)
    assert HANDOFF.read_bytes() == raw
    print(f"Validated {len(report['sha256'])} local artifacts and {report['local_links']} local links.")


if __name__ == "__main__":
    main()
