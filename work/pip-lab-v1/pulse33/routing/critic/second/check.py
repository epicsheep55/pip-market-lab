"""Exercise the local metadata-only selector. Never fetch a document or follow a link."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
from runpy import run_path


HERE = Path(__file__).resolve().parent
CASES = run_path(str(HERE / "controls.py"))
ORIGINS = {
    "microsoft": "https://blogs.microsoft.com",
    "nvidia": "https://blogs.nvidia.com",
    "google": "https://blog.google",
    "amazon": "https://press.aboutamazon.com",
}


def exercise(discover):
    failures, counts = Counter(), Counter()
    for slug, origin in ORIGINS.items():
        scenarios = list(CASES["controls"](origin))
        names = [x.label for x in scenarios]
        if len(set(names)) != len(names):
            raise AssertionError("duplicate control")
        for case in scenarios:
            expected = case.expected[0] if case.expected else None
            counts["eligible" if expected else "held"] += 1
            try:
                result = discover(slug, case.page)
            except Exception as exc:
                failures[case.label + "/" + type(exc).__name__] += 1
                continue
            if result != expected:
                failures[case.label] += 1
        for foreign in ORIGINS.keys() - {slug}:
            counts["cross_binding"] += 1
            if discover(foreign, scenarios[0].page) is not None:
                failures["wrong_issuer"] += 1
    return dict(counts), dict(failures)


def boundaries(discover):
    page, declare = CASES["page"], CASES["declaration"]
    body = page(declare("/feed.xml"))
    positive = body + b" " * (131072 - len(body))
    if discover("amazon", positive) != ORIGINS["amazon"] + "/feed.xml":
        raise AssertionError("exact head limit")
    invalid = [
        b"", b"\xff" + body, positive + b" ", "untrusted.html", None, bytearray(body),
        page(declare("/comments/feed/")), page(declare("/comments.xml")),
        page(declare("/feed.xml", extra=" disabled")), page(declare("/RSS.XML/")),
        page('<meta http-equiv="refresh" content="0">' + declare("/feed.xml")),
        page("<noscript>" + declare("/feed.xml") + "</noscript>"),
        page("<svg>" + declare("/feed.xml") + "</svg>"),
    ]
    for i, value in enumerate(invalid):
        if discover("amazon", value) is not None:
            raise AssertionError("invalid head case " + str(i))
    for slug in ("alphabet", "apple", "unknown", "Amazon", None):
        if discover(slug, body) is not None:
            raise AssertionError("unapproved issuer")
    return dict(exact_head_bound=1, invalid_head_cases=len(invalid), unsupported_issuers=5)


def check():
    root = HERE.parents[1] / "second"
    previous = root / "initial_discovery.py"
    if sha256(previous.read_bytes()).hexdigest() != "c0b06c042e4b30eaae57c07e2f1bbdbb674952c325bbb97f01f94a8fd2c1c177":
        raise AssertionError("original changed")
    api = run_path(str(root / "discovery.py"))
    first = run_path(str(previous))["discover"]
    counts, failed = exercise(api["discover"])
    if failed:
        raise AssertionError(failed)
    structural = CASES["structural"]()
    for slug, origin in ORIGINS.items():
        for label, raw in structural.items():
            if first(slug, raw) != origin + "/feed.xml":
                raise AssertionError("missing historical witness " + label)
            if api["discover"](slug, raw) is not None:
                raise AssertionError("remaining ambiguity " + label)
    earlier = root / "revised_discovery.py"
    if sha256(earlier.read_bytes()).hexdigest() != "4c86410965b24de143e91ecc5e91ab36ddb92989cf5935605b7e5ca6526eae9a":
        raise AssertionError("intermediate revision changed")
    middle = run_path(str(earlier))["discover"]
    repeated = CASES["page"]('<meta http-equiv="refresh" http-equiv="placeholder" content="0">' +
                             CASES["declaration"]("/feed.xml"))
    for slug, origin in ORIGINS.items():
        if middle(slug, repeated) != origin + "/feed.xml" or api["discover"](slug, repeated) is not None:
            raise AssertionError("conflicting refresh attributes")
    return dict(synthetic=counts, approved_origins=len(ORIGINS), external_requests=0,
                original_failures=len(structural), regression_cases=len(structural)*len(ORIGINS),
                refresh_regressions=4, remaining_in_test=0, **boundaries(api["discover"]))


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
