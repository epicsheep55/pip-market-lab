"""Extract public links and short XML-feed instructions exactly once."""
from html.parser import HTMLParser
import json
from pathlib import Path
import runpy

ROOT = Path(__file__).resolve().parent


class Inspect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.bits, self.links, self.main = [], [], False
        self.name = []
        self.link = None

    def handle_starttag(self, tag, attrs):
        if tag == "main":
            self.main = True
        if tag == "a":
            self.link = dict(attrs).get("href")
            self.name = []

    def handle_data(self, data):
        if self.main:
            self.bits.append(data)
        if self.link:
            self.name.append(data)

    def handle_endtag(self, tag):
        if tag == "main":
            self.main = False
        if tag == "a" and self.link:
            self.links.append((" ".join(" ".join(self.name).split()), self.link))
            self.link = None


def parse(raw):
    p = Inspect()
    p.feed(raw.decode("utf-8-sig"))
    relevant = ("XML","Treasury Bill Rates","Policies","Privacy","Disclaimer","Terms","Copyright","Usage")
    links = [item for item in p.links if any(t.lower() in item[0].lower() for t in relevant)]
    sentences = " ".join(" ".join(p.bits).split()).split(". ")
    facts = [s[:440] for s in sentences if any(t in s.lower() for t in
             ("xml", "bill rate", "year", "access", "available", "download", "rights", "permission"))]
    return dict(instructions=facts[:12], links=links[:20])


if __name__ == "__main__":
    assert json.loads((ROOT/"robots/Facts.json").read_bytes())["rules"][:2] == ["User-agent: *", "Allow: /"]
    print(runpy.run_path(str(ROOT/"public.py"))["once"]("docs", parse))
