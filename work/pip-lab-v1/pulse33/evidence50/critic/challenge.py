"""In-memory identity and timing checks. Contains only invented records."""
from copy import deepcopy
from xml.etree import ElementTree as ET


SEEN = "2026-12-30T16:55:00Z"
LISTING = dict(country="US", venue="XNAS", name="Example Inc. - Common Stock",
               symbol="EX", issuer_id="sec:cik:0000000123", kind="common")
ITEM = dict(pubDate="Tue, 29 Dec 2026 05:00:00 GMT", HaltDate="12/29/2026",
            HaltTime="10:30:00.010", IssueSymbol="EX", IssueName="Example Inc. Cmn",
            Market="NASDAQ", ReasonCode="M1")


def xml(items):
    root = ET.Element("rss", version="2.0")
    channel = ET.SubElement(root, "channel")
    ET.SubElement(channel, "pubDate").text = "Wed, 30 Dec 2026 05:00:00 GMT"
    for row in items:
        item = ET.SubElement(channel, "item")
        for key, text in row.items():
            if text is not None:
                ET.SubElement(item, key).text = text
    return ET.tostring(root, encoding="utf-8")


def proof(parse):
    failures = []
    checks = 0

    def test(label, records, inventory=(LISTING,), day=None, broken=False):
        nonlocal checks
        checks += 1
        try:
            output = parse(b"<rss><channel>" if broken else xml(records),
                           SEEN, deepcopy(list(inventory)))
            if broken:
                raise AssertionError("accepted malformed XML")
            expected = int(day is not None)
            if (output["items"] != len(records) or output["accepted"] != expected or
                    len(output["records"]) != expected or sum(output["counts"].values()) != len(records)-expected):
                raise AssertionError("miscount")
            if expected:
                row = output["records"][0]
                wanted = dict(symbol="EX", issuer_id=LISTING["issuer_id"], published_date=day,
                              published_utc=None, available_utc=SEEN, resumption_confirmed=None)
                if any(row[k] != v for k, v in wanted.items()):
                    raise AssertionError("identity, publication or availability changed")
        except ValueError:
            if not broken:
                failures.append([label, "batch rejected"])
        except Exception as exc:
            failures.append([label, str(exc) if type(exc) is AssertionError else type(exc).__name__])

    test("canonical", [ITEM], day="2026-12-29")
    test("same day", [ITEM | dict(pubDate="Wed, 30 Dec 2026 05:00:00 GMT",
                                  HaltDate="12/30/2026")], day="2026-12-30")
    test("elapsed schedules", [ITEM | dict(ResumptionDate="12/30/2026",
         ResumptionQuoteTime="08:00:00", ResumptionTradeTime="08:00:00")], day="2026-12-29")
    test("seventh day", [ITEM | dict(pubDate="Wed, 23 Dec 2026 05:00:00 GMT",
                                    HaltDate="12/23/2026")], day="2026-12-23")
    test("eighth day", [ITEM | dict(pubDate="Tue, 22 Dec 2026 05:00:00 GMT", HaltDate="12/22/2026")])
    test("future item", [ITEM | dict(pubDate="Thu, 31 Dec 2026 05:00:00 GMT", HaltDate="12/31/2026")])
    test("future halt", [ITEM | dict(HaltDate="12/31/2026")])
    test("calendar impossibility", [ITEM | dict(HaltDate="11/31/2026")])
    test("clock impossibility", [ITEM | dict(HaltTime="24:00:00.000")])
    test("missing item date despite channel date", [ITEM | dict(pubDate=None)])
    test("missing effective day", [ITEM | dict(HaltDate=None)])
    test("missing effective time", [ITEM | dict(HaltTime=None)])
    test("ticker only", [ITEM | dict(IssueName=None)])
    test("similar issuer", [ITEM | dict(IssueName="Example Holdings Inc. Cmn")])
    test("class omitted", [ITEM | dict(IssueName="Example Inc.")])
    test("other class", [ITEM | dict(IssueName="Example Inc. Preferred")])
    test("wrong venue", [ITEM | dict(Market="NYSE")])
    test("unknown symbol", [ITEM | dict(IssueSymbol="EXA")])
    test("unknown reason", [ITEM | dict(ReasonCode=None)])
    test("non-corporate halt", [ITEM | dict(ReasonCode="T1")])
    test("duplicate item", [ITEM, ITEM])
    test("identity conflict", [ITEM, ITEM | dict(IssueName="Elsewhere Ltd. Cmn")])
    test("code conflict", [ITEM | dict(ReasonCode="T1"), ITEM])
    test("duplicate inventory", [ITEM], [LISTING, LISTING])
    test("changed issuer id", [ITEM], [LISTING, LISTING | dict(issuer_id="sec:cik:0000000124")])
    test("one issuer multiple symbols", [ITEM], [LISTING, LISTING | dict(symbol="EXB")])
    test("no issuer id", [ITEM], [LISTING | dict(issuer_id=None)])
    test("other listing venue", [ITEM], [LISTING | dict(venue="XNYS")])
    test("other listing country", [ITEM], [LISTING | dict(country="IL")])
    test("corrupt body", [], broken=True)
    return dict(checks=checks, passed=checks-len(failures), failures=failures, synthetic=True)
