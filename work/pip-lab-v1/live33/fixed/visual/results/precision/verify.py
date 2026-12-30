"""Offline cross-check for the two artificial examples. No file supplied by an operator."""
from collections import Counter
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from runpy import run_path

HERE = Path(__file__).resolve().parent
READER = HERE.parents[2] / "evidence50/field/second.py"
RENDER = HERE.parent / "render.py"
examples = run_path(str(HERE / "examples.py"))["examples"]
# Independent handwritten expectations in the order success, failure, late, missing, still fresh.
ZERO = (0, 0, 0, 0, 0)
ABSENT = (0, 0, 0, 1, 0)
EXPECTED = {
    "mixed": (
        {50: ((1, 1, 0, 0, 0), (0, 1, 1, 0, 0)), 82: (ZERO, (0, 1, 0, 0, 0))},
        {50: ((0, 1, 0, 0, 0), ZERO), 75: (ZERO, (1, 1, 0, 0, 0)), 82: ((0, 0, 1, 0, 0), ZERO)},
        {50: ((1, 0, 0, 1, 1), (1, 0, 0, 0, 0)), 75: (ZERO, (0, 0, 1, 0, 0))},
    ),
    "missing": ({50: (ABSENT, ZERO)}, {50: (ZERO, ZERO)}, {50: (ZERO, ZERO)}),
}
# First reason, original slot and optional gross minimum, keyed by synthetic position.
DECISIONS = {
    "mixed": {
        (1, 1): ("entry_refused", None), (2, 1): ("sale_refused", None),
        (2, 2): ("unsupported", None), (3, 2): ("timeout", None),
        (4, 1): ("expired_after_review", 485000), (5, 1): ("aborted", None),
        (6, 1): ("expired", None), (6, 2): ("invalid", None),
        (8, 1): ("expired_after_review", 742501), (9, 1): ("absent", None),
        (10, 1): ("expired_after_review", 499999), (11, 1): ("timeout", None),
        (12, 1): ("current", 510001),
    },
    "missing": {(1, 1): ("absent", None)},
}
# Visible positions and slot labels are checked independently of data-* attributes.
MIXED_POSITIONS = (
    "Assigned 1 · Preflight denied 1 · Not selected 1",
    "Assigned 2 · Preflight unknown 1",
    "Assigned 1 · Repeat 1 · Already started 1",
    "Assigned 1", "Assigned 1 · Repeat 1", "Assigned 2", "Empty scan",
    "Assigned 1", "Assigned 1", "Assigned 1", "Assigned 1", "Assigned 1",
)
REASONS = {
    (1, "A", 500000): ["Buy refused 1"],
    (1, "B", 500000): ["Sale refused 1", "Timed out 1"],
    (1, "B", 820000): ["Unsupported 1"],
    (2, "A", 500000): ["Invalid evidence 1"],
    (2, "B", 750000): ["Stopped 1"],
    (2, "A", 820000): ["Expired 1"],
    (3, "B", 750000): ["Timed out 1"],
}
MINIMUM = {
    (1, "A", 500000): (4, "0.485000"),
    (2, "B", 750000): (8, "0.742501"),
    (3, "B", 500000): (10, "0.499999"),
    (3, "A", 500000): (12, "0.510001"),
}


def require(condition, detail):
    if not condition:
        raise ValueError(str(detail))


def expected(name):
    return {(i, arm, amount * 10000): values
            for i, sizes in enumerate(EXPECTED[name], 1)
            for amount, arms in sizes.items() for arm, values in zip("AB", arms, strict=True)}


def verify_report(name, raw, result):
    want = expected(name)
    require(result["sha256"] == sha256(raw).hexdigest(), "input digest")
    require(result["assigned"] == len(DECISIONS[name]) and result["breaches"] == [], "assignment")
    require(result["market"] == [1, 4] and result["fresh_sales"] == [0, 100], "existing progress")
    require(result["credit_added"] == result["verified_trades"] == 0, "synthetic credit")
    require(all(result[k] is False for k in ("market_reviewed", "application_evidence", "live_authority")),
            "reference-only scope")
    unresolved = [] if name == "mixed" else list(range(4, 13))
    require(result["unresolved_positions"] == unresolved, "missing screen did not stop assignment")
    by_decision = {}
    arms = []
    skipped = Counter()
    for number, block in enumerate(result["rounds"], 1):
        require(block["round"] == number and len(block["positions"]) == 4, "round")
        for p in block["positions"]:
            i = len(arms) + 1
            arms.append(p["arm"])
            require(p["position"] == i, "shifted position")
            require(p["empty"] is (i == (7 if name == "mixed" else 3)), "empty screen")
            require(p["missing"] is (name == "missing" and (i == 4 or i >= 6)), "absent screen")
            require((p["state"] == "unresolved") == (i in unresolved), "resumed beyond gap")
            skipped.update(p["rows"])
        for cell in block["groups"]:
            key = (number, cell["arm"], cell["amount"])
            s, f, late, missing, fresh = want.pop(key)
            assigned = s + f + late + missing
            require(cell["assigned"] == assigned and cell["still_fresh"] == fresh, key)
            require(cell["counts"] == dict(success=s, failure=f, late=late, missing=missing), key)
            require(cell["availability"] == ([s, assigned] if assigned else None), key)
            require(len(cell["decisions"]) == assigned, key)
            for item in cell["decisions"]:
                i, j = item["position"], item["slot"]
                require((i, j) not in by_decision and (i-1)//4 + 1 == number and arms[i-1] == key[1], key)
                why, minimum = DECISIONS[name][i, j]
                require(item["reason"] == why, (i, j))
                require(item["gross_ratio"] == ([minimum, key[2]] if minimum else None), (i, j))
                code = None if why == "absent" else "demo_pair" if minimum else "demo_" + why
                require(item["first_code"] == code, (i, j))
                by_decision[i, j] = (why, minimum)
    require(not want and by_decision == DECISIONS[name] and "".join(arms) == "ABBABAABABBA", "result coverage")
    counts = (dict(assigned=13, repeat=2, preflight_blocked=1, not_selected=1,
                   already_started=1, preflight_unknown=1) if name == "mixed" else
              dict(assigned=1, preflight_blocked=1, unresolved=1))
    require(dict(skipped) == counts, "original row attribution")
    return True


class Table(HTMLParser):
    """Read rendered values within the corresponding arm, size and round."""
    def __init__(self, html):
        super().__init__()
        self.rounds, self.positions, self.labels = [], [], {}
        self.round = self.cell = None
        self.items, self.headers = [], []
        self.label = None
        self.feed(html)
        self.close()
        require(self.round is None and self.cell is None, "unclosed table")

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "section" and "data-round" in attrs:
            require(self.round is None, "nested round")
            self.round = int(attrs["data-round"])
            self.rounds.append(self.round)
        if tag == "li" and "data-position" in attrs:
            self.positions.append((self.round, int(attrs["data-position"])))
            self.label = []
            self.items.append(self.label)
        if tag == "th":
            self.label = []
            self.headers.append(self.label)
        if tag == "td" and "data-arm" in attrs:
            key = (self.round, attrs["data-arm"], int(attrs["data-amount"]))
            require(self.cell is None and key not in self.labels, "duplicate cell")
            self.cell = key
            self.labels[key] = []

    def handle_data(self, data):
        if self.cell is not None:
            self.labels[self.cell].append(data)
        if self.label is not None:
            self.label.append(data)

    def handle_endtag(self, tag):
        if tag in ("li", "th"):
            self.label = None
        if tag == "td":
            self.cell = None
        if tag == "section":
            self.round = None


def check(name, html):
    table = Table(html)
    want = expected(name)
    require(table.rounds == [1, 2, 3], "round sequence")
    require(table.positions == [((n-1)//4 + 1, n) for n in range(1, 13)], "position sequence")
    require(list(table.labels) == list(want), "missing, swapped, pooled or extra size")
    headers = []
    for sizes in EXPECTED[name]:
        headers.extend(["USDC", "Order", "Build"])
        headers.extend(f"0.{cents:02d}" for cents in sizes)
    require(["".join(h).strip() for h in table.headers] == headers, "visible table headers")
    for i, chunks in enumerate(table.items, 1):
        label = " ".join(" ".join(chunks).split())
        arm = "Order" if i in (1, 4, 6, 7, 9, 12) else "Build"
        require(label.startswith(f"{i} · {arm} "), label)
        if name == "mixed":
            require(label.endswith(MIXED_POSITIONS[i - 1]), label)
        elif i <= 3:
            require(label.endswith(("Assigned 1", "Preflight denied 1", "Empty scan")[i - 1]), label)
        else:
            require("Unresolved" in label and ("Missing scan" in label) == (i != 5), label)
    require(("New assignments stopped at scan 4." in html) == (name == "missing"), "stop marker")
    for phrase in ("Order uses 0.74%", "Build uses 0.75%", "1/4", "0/100", "No trading permissions changed."):
        require(phrase in html, phrase)
    for key, (s, f, late, missing, fresh) in want.items():
        text = " ".join(" ".join(table.labels[key]).split())
        n = s + f + late + missing
        if not n:
            require(text == "No assignments", (key, text))
            continue
        require("No assignments" not in text and re.findall(r"\d+/\d+", text) == [f"{s}/{n}"], (key, text))
        for label, value in (("failed", f), ("late", late), ("missing", missing), ("fresh at follow-up", fresh)):
            require(re.findall(rf"\b(\d+) {re.escape(label)}\b", text) == [str(value)], (key, label, text))
        reasons = REASONS.get(key, []) if name == "mixed" else []
        require(len(reasons) == f + late and all(reason in text for reason in reasons), (key, reasons))
        minimum = MINIMUM.get(key) if name == "mixed" else None
        printed = re.findall(r"Scan (\d+), slot 1 · minimum before costs (\d+\.\d{6}) USDC", text)
        require(printed == ([(str(minimum[0]), minimum[1])] if minimum else []), (key, printed))
    return True


def verify(with_html=True):
    reader = run_path(str(READER))
    render = run_path(str(RENDER))["render"] if with_html else None
    for name, study in examples().items():
        raw = reader["canonical"](study)
        require(raw == json.dumps(study, sort_keys=True, separators=(",", ":")).encode(), "unstable input")
        report = reader["calculate"](raw)
        verify_report(name, raw, report)
        if with_html:
            output = render(raw)
            require("Synthetic example" in output, "unlabeled demonstration")
            check(name, output)
            try:
                render(raw, b"{}")
            except ValueError:
                pass
            else:
                raise ValueError("mismatched review accepted")
        print(name, report["assigned"], "assignments,", len(expected(name)), "cells,", report["sha256"])
    return True


if __name__ == "__main__":
    verify()
