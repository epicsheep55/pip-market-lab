"""Only artificial 60-cent study fixtures. Python 3.12 -B -I -S."""
from html.parser import HTMLParser


class Labels(HTMLParser):
    """Collect the printed text of unique visible IDs without launching a browser."""
    void = set("area base br col embed hr img input link meta param source track wbr".split())

    def __init__(self):
        super().__init__()
        self.stack = []
        self.labels = {}
        self.visible = []

    def handle_starttag(self, tag, attrs):
        attr = dict(attrs)
        hidden = (self.stack and self.stack[-1][2]) or tag in ("head", "script", "style", "template")
        hidden = bool(hidden or "hidden" in attr or attr.get("aria-hidden") == "true")
        key = attr.get("id")
        if key and not hidden:
            assert key not in self.labels, f"Duplicate ID {key}"
            self.labels[key] = []
        if tag not in self.void:
            self.stack.append((tag, key, hidden))

    def handle_endtag(self, tag):
        if tag not in self.void:
            assert self.stack and self.stack.pop()[0] == tag, tag

    def handle_data(self, value):
        if self.stack and not self.stack[-1][2]:
            self.visible.append(value)
            for _, key, _ in self.stack:
                if key:
                    self.labels[key].append(value)


def check_labels(html, expected):
    labels = Labels()
    labels.feed(html)
    labels.close()
    assert not labels.stack
    for key, target in expected.items():
        actual = " ".join("".join(labels.labels.get(key, [])).split())
        assert actual == target, (key, actual, target)
    return " ".join(" ".join(labels.visible).split())


def counts(data):
    """Count only explicit assignments, even on incomplete screens."""
    assert data["source"] == "synthetic"
    positions = data["positions"]
    assert [p["position"] for p in positions] == list(range(1, 13))
    slots = [s for p in positions for s in p["slots"]]
    assigned = sum(s["assigned"] is True for s in slots)
    verified = sum(s["assigned"] is True and s["stage"] == "verified" and
                   s["reason"] == "matched" and s["minimum"] == 591153 for s in slots)
    return dict(assigned=str(assigned), verified=str(verified),
                availability=f"{verified} of {assigned}" if assigned else "No estimate",
                partial=str(sum(p["state"] == "partial" for p in positions)),
                repeats=str(sum(s["stage"] == "repeat" for s in slots)),
                unseen=str(sum(p["state"] == "missing" for p in positions)))


def check(data, html):
    check_labels(html, counts(data))
    return True
