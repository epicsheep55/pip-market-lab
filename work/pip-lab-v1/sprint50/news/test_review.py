"""PIP-608 review tests. Fictional bytes stay in memory. No access to observation files."""
from pathlib import Path
import json
import runpy
import sys

HERE = Path(__file__).resolve().parent
R = runpy.run_path(str(HERE / "review.py"))
S = R["load_study"]()
stamp, encode = S["stamp"], S["encode"]
digest, require = R["digest"], R["require"]


def fixture(slot):
    t, sec = S["SLOTS"][slot], S["SEC"]
    def after(seconds):
        return stamp(t + seconds * sec)
    def quote(sym):
        a = {"ap": 100, "bp": 99.99}
        if slot == "later":
            a = {"ap": 100.26, "bp": 100.25} if sym == "AAPL" else {"ap": 100.21, "bp": 100.2}
        return {**a, "as": 10, "bs": 10, "ax": "V", "bx": "V", "c": ["R"], "z": "C", "t": after(8)}
    names = ["AAPL", "AMZN", "GOOG", "GOOGL", "NVDA"]
    source = dict(slot=slot, started=after(1), checked=after(3), provider=after(2), requested=after(6),
                  seen=after(9), feed="iex", currency="USD", symbols=S["M"]["symbols"],
                  open=True, research_only=True, orders=0, quote_page=dict(quotes={s: quote(s) for s in names}))
    if slot == "opening":
        article = dict(id=1, source="fiscal.ai", created_at=after(-95), updated_at=after(-90), symbols=["AAPL"])
        source.update(news_start=S["NEWS"], news_seen=after(4), news_page=dict(news=[article], more=False))
    return source


def pack(a, b=None, final=True):
    # Synthetic proof producer, independent of review. No real reservation, copy or observation.
    files = {}
    for src in [a, b]:
        if src is None:
            continue
        slot = src["slot"]
        t = S["SLOTS"][slot]
        link = digest(files["opening.seal.json"]) if slot == "later" else None
        start = dict(slot=slot, time=stamp(t), version=R["VERSION"], opening=link)
        raw = encode(src)
        proof = dict(source=src, raw_hash=digest(raw), checked=S["derive"](src), start=start,
                     guard=R["budget"](S), version=R["VERSION"])
        files.update({slot + ".started": encode(start), slot + ".raw.json": raw, slot + ".json": encode(proof)})
        hashes = {suffix: digest(files[slot + suffix]) for suffix in (".started", ".raw.json", ".json")}
        files[slot + ".seal.json"] = encode(dict(slot=slot, recorded=stamp(t + 10 * S["SEC"]),
                                                version=R["VERSION"], hashes=hashes))
    if final:
        files["Result.json"] = encode(S["outcome"](a, b))
    return files


def tests():
    checks = []
    def passed(condition, name):
        require(condition, name)
        checks.append(name)
    def read(files):
        result = R["review"](S, files)
        json.dumps(result, allow_nan=False)
        return result
    def refused(fn, name):
        try:
            fn()
        except (KeyError, TypeError, ArithmeticError, ValueError):
            checks.append(name)
        else:
            raise AssertionError(name)
    a, b = fixture("opening"), fixture("later")
    passed(read({})["state"] == "no sealed evidence", "no evidence")
    passed(read({"opening.incomplete": b""})["state"] == "unsealed opening", "incomplete attempt")
    refused(lambda: read({"HOLD": b""}), "withheld study")
    refused(lambda: read({"later.incomplete": b""}), "orphan later attempt")
    first = pack(a, final=False)
    opening = read(first)
    passed(opening["cash"] is None and opening["prices"]["coverage"]["fixed_priced"] is None
           and opening["pair"]["state"] == "opening selection only", "pending has no performance")
    pending = read(pack(a, b, final=False))
    passed(pending["cash"] is None and len(pending["prices"]["unscored_later_panel"]) == 21,
           "unscored second panel")
    missing = read(pack(a))
    passed(missing["later_expiry_needs_review"] and not missing["later_attempt_present"]
           and missing["cash"]["results"]["AAPL"]["cases"]["5"]["ending_cash"] is None,
           "reported gap requires expiry review")
    partial = read({**pack(a), "later.incomplete": b""})
    passed(partial["later_attempt_present"] and partial["later_expiry_needs_review"],
           "partial later attempt is preserved")
    empty = dict(a, quote_page=dict(quotes={}))
    unentered = read(pack(empty))
    passed(unentered["state"] == "no quantity to price" and not unentered["later_expiry_needs_review"]
           and unentered["cash"]["unique_entered_companies"] == 0, "zero entries require no second reading")
    refused(lambda: read({**pack(empty), "later.incomplete": b""}), "no later attempt without quantity")
    files = pack(a, b)
    ok = read(files)
    passed(ok["pair"]["ahead_at_both_costs"] and not ok["pair"]["above_cash_at_both_costs"]
           and ok["pair"]["cases"]["5"]["tagged_net_usd"] == "-0.50125",
           "ahead of control but below cash")
    passed(ok["cash"]["ticker_count"] == ok["cash"]["unique_companies"] == 4
           and ok["prices"]["coverage"]["fixed_priced"] == 4, "no repeated ticker credit")
    short = fixture("later")
    short["quote_page"]["quotes"]["AAPL"]["bs"] = 9
    gap = read(pack(a, short))
    passed(gap["prices"]["holdings"]["AAPL"]["shortage"] == 1
           and gap["pair"]["state"] == "unpriced comparison"
           and gap["cash"]["tagged_minus_control_pp"] is None, "one unit short blocks the pair")
    alphabet = fixture("opening")
    alphabet["news_page"]["news"][0]["symbols"] = ["GOOG"]
    both = read(pack(alphabet, b))
    passed(both["cash"]["ticker_count"] == 5 and both["cash"]["unique_companies"] == 4
           and both["selection"]["control"] == "AAPL", "two Alphabet classes count as one company")
    for page, reason in ((dict(news=[], more=False), "no new publications"),
                         (dict(news=[], more=True), "news incomplete")):
        sample = read(pack(dict(a, news_page=page), b))
        passed(sample["pair"]["reason"] == reason and sample["prices"]["coverage"]["fixed_priced"] == 4, reason)
    old = fixture("opening")
    old["news_page"]["news"][0]["created_at"] = stamp(S["ns"](S["NEWS"]) - 1)
    old_report = read(pack(old, b))
    passed(old_report["news_flow"]["old_original_updated_in_window"] == 1
           and old_report["pair"]["state"] == "no pair", "old original with new revision")
    def edited(name, key, val, rehash=False):
        modified = files.copy()
        obj = json.loads(modified[name])
        cursor = obj
        for part in key[:-1]:
            cursor = cursor[part]
        cursor[key[-1]] = val
        modified[name] = encode(obj)
        if rehash:
            slot, suffix = name.split(".", 1)
            label = slot + ".seal.json"
            seal = json.loads(modified[label])
            seal["hashes"]["." + suffix] = digest(modified[name])
            modified[label] = encode(seal)
        return read(modified)
    refused(lambda: edited("opening.json", ["checked", "selection", "published"], None, True),
            "rehashed opening with altered publication")
    refused(lambda: edited("opening.json", ["checked", "selection", "complete"], 1, True),
            "rehashed Boolean swapped for integer")
    refused(lambda: edited("later.started", ["opening"], "changed", True), "later seal links to wrong opening")
    refused(lambda: edited("later.seal.json", ["recorded"], b["started"]), "seal precedes receipt")
    refused(lambda: edited("opening.raw.json", ["orders"], 1), "altered raw evidence")
    refused(lambda: edited("Result.json", ["validation", "original_choice"], 1), "changed validation type")
    refused(lambda: edited("Result.json", ["results", "AAPL", "cases", "5", "net"], "0"), "changed result")
    no_amzn = fixture("opening")
    del no_amzn["quote_page"]["quotes"]["AMZN"]
    files = pack(no_amzn, b)
    refused(lambda: edited("Result.json", ["results", "AMZN", "why"], "under one share"),
            "changed missing reason")
    refused(lambda: edited("Result.json", ["results", "AMZN", "cases"], {"5": {"net": "1"}}),
            "invented return on missing entry")
    return dict(fictional_only=True, new_market_observations=0, tests=len(checks),
                passed=checks, frozen_manifest_sha256=R["VERSION"])


if __name__ == "__main__":
    require(sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and __debug__, "use Python 3.12 -B -I -S")
    print(json.dumps(tests(), indent=2))
