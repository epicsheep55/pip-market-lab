"""Read only the fixed lab files as bytes. Never import a collector or replay a quote."""
from hashlib import sha256
import json
from pathlib import Path


_ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "execution/round25/Team.json": "e034bd2aba35fb4de6d23fe64f6e1e4c8365eb6beb5e4bd2a6c9d021dd6d95b4",
    "execution/round25/fee_room/rule.py": "f846fe0083993d8a017be8cbad15b509dcbc1108bfc278924ca6c4964744e7b4",
    "execution/round25/validate.py": "aa970a7fbf0f1ccfe5761412e0cff52a0821caa69dd64490f945263b4f75c918",
    "execution/round27/Team.json": "6c32fac362519d437fdd588a1a5d53f1a1b74f76e381896db1d8edff362199cf",
    "execution/round27/lot_floor/rule.py": "735188c27ac4aa006dc55a43071f3dac15f9d7729c50e678d0bf5176b41e8903",
    "execution/round27/handoff.py": "586b7e4a6d32faf816d0707fa60443280883290ce8a246d18feb2557641437f9",
    "steps/Pair.md": "7cd224c168cea408bb54798d0879109fe6f070840585e13129caa5f949527482",
    "steps/Filter.md": "9d7d846dea7830b2aa6357fed9d31fd41ed4867e7090084fcae20312d8817770",
    "steps/pair.py": "61b3cfe8ee3b1e69c9ae0d1db3b33fd196bd78a57ea3ba6560d1d1e2bc91814d",
    "steps/limit.py": "a6c38d6cca7f9c420d75d6920b59eeca75e3da2fdf62075f091d7ea7ff797761",
    "steps/initial.json": "3b269a27853fffb7a643fd5da6829a008828dc052e4990f34f34f6d48d2ecace",
    "steps/back.json": "be0d81b57d70780264bb0307f3f5a8c7f90bfa275c5d6813ea011b89cfe28182",
    "steps/later.json": "df65d7b25da4c4bcd5a4ced9f41ca5777103ecae92acfdded7c0141dbda5812d",
    "steps/Filtered.json": "a29b5954cc5f924e810f251bd4cd500b37928fcc8116c9d0e04896cab3efda4e",
}
_ENDPOINT = "https://api.jup.ag/swap/v2/order"


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _read():
    files = {}
    for name in SOURCES:
        path = _ROOT / name
        _require(path.resolve() == path and path.is_relative_to(_ROOT), "Unexpected record path")
        files[name] = path.read_bytes()
    return files


def _check(files):
    _require(files.keys() == SOURCES.keys(), "Unexpected or missing record")
    for name, expected in SOURCES.items():
        _require(type(files[name]) is bytes and sha256(files[name]).hexdigest() == expected,
                 "Changed retained file " + name)
        if name.startswith("execution/") and name.endswith(".py"):
            _, stage, item = name.split("/", 2)
            manifest = json.loads(files[f"execution/{stage}/Team.json"])
            _require(manifest["sha256"][item] == expected, "Execution seal mismatch")

    def contains(name, *statements):
        text = files[name].decode("utf-8")
        _require(all(s in text for s in statements), "Recheck method in " + name)

    # Compare documented source tests only. No route or amount is evaluated.
    contains("execution/round27/handoff.py", 'round25/validate.py', "earlier=prior.assess(s)",
             'earlier["pair_consistent"]', 'add("provenance",path.check(x))')
    contains("execution/round27/lot_floor/rule.py", f'ORDER = "{_ENDPOINT}"',
             '_same(receipt["source"], ORDER)', '_same(receipt["requested_bps"], 74)',
             'receipt["public_only"] is not True', 'receipt["error_free"] is not True',
             '_same(screen.get("profile"), "screen74")')
    contains("execution/round25/validate.py", 'threshold=_rule("fee_room").check', "rehearsal_only")
    contains("execution/round25/fee_room/rule.py", "0 <= slip <= 75 if screen else slip == 75",
             "abs(minimum * 10000 - out * (10000 - slip)) < 10000",
             "minimum * 10000 >= out * 9925", "minimum == (out * 9925 + 9999) // 10000")
    contains("steps/pair.py", _ENDPOINT + "?inputMint=", "&slippageBps=75&",
             "Request(uri,headers=", "number(raw.get('slippageBps'))==75",
             "abs(bound*10000-out*9925)<=10000", "tolerance=75")
    contains("steps/limit.py", "Request('https://api.jup.ag/swap/v2/'+one,headers=",
             "query='order?'+urlencode", "slippageBps=75", "out.update(details(r,a,b,q))")
    legs = []
    parent = None
    for stage in ("initial", "back", "later"):
        name = f"steps/{stage}.json"
        row = json.loads(files[name])
        _require(row["reader"] == SOURCES["steps/pair.py"] and row["plan"] == SOURCES["steps/Pair.md"]
                 and row["parent"] == parent and row["stage"] == stage and row["ok"] is True
                 and row["complete_fields"]["slippageBps"] is True, "Practice link changed")
        legs.append(row)
        parent = SOURCES[name]
    filtered = json.loads(files["steps/Filtered.json"])
    _require(filtered["plan"] == SOURCES["steps/Filter.md"] and filtered["code"] == SOURCES["steps/limit.py"]
             and filtered["record"] == SOURCES["steps/back.json"], "Filtered practice link changed")
    # The filtered 'source' is a static file fingerprint, not the quote server.
    contains("steps/limit.py", "source=sha(SOURCE)")
    legs.extend([filtered["purchase"], filtered["sale"]])
    _require(all(type(r["tolerance"]) is int and r["tolerance"] == 75 and r["transaction"] is False
                 for r in legs), "Unexpected practice tolerance or transaction")
    return {
        "screen_requested_bps": 74,
        "screen_reported_bps_range": [0, 75],
        "screen_max_after_rounding_bps": 75,
        "screen_rounding": "Less than one raw unit of error and at least 99.25% of quoted output.",
        "practice_configured_bps": 75,
        "practice_legs_with_75_bps": len(legs),
        "practice_rounding": "Original reader allowed up to one raw unit of error. Round 25 rehearsal requires rounding up.",
        "declared_endpoint": _ENDPOINT,
        "practice_method": "Public GET configured in the practice readers.",
        "endpoint_independently_verified": False,
        "transferable": False,
        "reason": "A reported 75 cannot prove a request for 74. The files cannot independently verify the endpoint contacted or the request sent on each leg.",
    }


def proof():
    return _check(_read())
