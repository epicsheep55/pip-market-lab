"""Verify saved anonymous discovery rows and the visible Coverage.html figures offline."""
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from html.parser import HTMLParser
import json
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[2] / "operator/coverage"
PAGE = HERE.parent / "Coverage.html"


def need(ok, reason):
    if not ok:
        raise ValueError(str(reason))


def pinned(path, digest):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest() == digest, path.name)
    return json.loads(raw)


def facts():
    out = pinned(LAB / "Outcome.json", "35e0c6fc5f375fd75ec667467fdf4a4a5387dfea50f820feb2568dce769a2c6a")
    seals = out["hashes"]
    record = {key: pinned(LAB / "first" / key, digest) for key, digest in seals.items()}
    stream = record["Discovery.json"]
    reg = record["Research.json"]
    need(reg["scope"] == "Unfunded public discovery only", "scope")
    need(stream["activity"] == out["actual_calls"] == {"dex_quotes":36, "gecko_lists":5, "listing":24},
         "public discovery reads only")
    events, prev = [], "Research.json"
    for block in ("Block1.json", "Block2.json", "Block3.json"):
        need(record[block]["previous"] == seals[prev] and len(record[block]["events"]) == 4, block)
        events.extend(record[block]["events"])
        prev = block
    need(events == stream["events"] and stream["end"] == seals[prev] and stream["halt"] is None, "chain")
    ranked, hints, seen, protected = set(), set(), set(), set()
    uses, movable, visible = Counter(), [], []
    eligible_rows, total_rows, slots = 0, 0, 0
    end = reg["start_us"]
    for i, (event, report) in enumerate(zip(events, out["positions_by_case"], strict=True), 1):
        need(i == event["position"] == report["position"], "position")
        need(end <= event["start_us"] <= event["finish_us"] < reg["until_us"], "clocks")
        end = event["finish_us"]
        need(event["state"] == event["health"]["state"] == "partial" and report["partial"], "partial")
        rows = {r["coin"]: r for r in event["rows"]}
        base = event["baseline"]
        need(len(rows) == len(event["rows"]) == report["ranked"], "ranked rows")
        need(len(base) == len(set(base)) == 3 and base == event["chosen"], "paired choices")
        eligible = {k for k, r in rows.items() if r["valid"] and r["canonical"] and r["tier"] > 0}
        need(len(eligible) == report["eligible"] and set(base) <= eligible, "activity")
        candidates = eligible - seen - set(base)
        if i <= 4:
            need([j for j, coin in enumerate(base, 1) if coin in seen] == ([] if i == 1 else [1]),
                 "only protected lead slots repeat before screen five")
        locked_now = {k for k in base if rows[k]["ready"] or rows[k]["surge"] or rows[k]["tier"] == 3}
        visible.append(eligible)
        if i == 7:
            need(len(eligible) == 5 and eligible <= seen, "screen seven needs five previous picks")
            need(rows[base[1]]["tier"] == 2 and
                 sorted(rows[k]["tier"] for k in eligible - set(base)) == [1, 1],
                 "both outside hints below the required activity tier")
        if i >= 5:
            need(not candidates, "unused qualifying alternative")
        # Count each protected repeat once, in priority order. History uses earlier selections only.
        for slot, coin in enumerate(base, 1):
            if coin not in seen:
                uses["new"] += 1
            elif slot == 1:
                uses["lead"] += 1
            elif coin in protected:
                uses["history"] += 1
            elif coin in locked_now:
                uses["current"] += 1
            else:
                movable.append((i, slot))
                need(not candidates, "an unseen positive-tier option remained")
        need(event["edges"] == report["eligible_slot_pairs"] == 0 and not report["changed"], "changes")
        ranked.update(rows)
        hints.update(eligible)
        seen.update(base)
        protected.update(locked_now)
        eligible_rows += len(eligible)
        total_rows += len(rows)
        slots += len(base)

    need(uses == {"new":12, "lead":11, "history":9, "current":3}, "slot protections")
    need(movable == [(7, 2)] and (total_rows, eligible_rows) == (526, 73), "movable repeat")
    need(hints - seen == {38}, "only one hinted coin never picked")
    need([i for i, group in enumerate(visible, 1) if 38 in group] == [1, 2, 3, 4], "activity window")
    tiers = [next(r["tier"] for r in event["rows"] if r["coin"] == 38) for event in events]
    need(tiers == [2, 2, 1, 1] + [0]*8, "thirteenth name")
    need(out["control"] == out["rotated"] == len(seen) and out["slots"] == slots, "count")
    need(out["upper"] == out["additional"] == out["screens_with_option"] == out["market_credit"] == 0,
         "no additional names")
    need(out["partial"] == 12 and not out["full_source"] and out["profit_estimate"] is None, "limits")
    times = [datetime.fromtimestamp(t//1000000, UTC).isoformat() for t in (events[0]["start_us"], end)]
    need(times == ["2026-12-30T14:47:20+00:00", "2026-12-30T14:52:50+00:00"], "interval")
    return dict(ranked=len(ranked), hinted=len(hints), picked=len(seen), added=out["additional"],
                appearances=slots, repeats=slots-len(seen))


class Content(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.stack, self.labels, self.screens, self.body = [], {}, [], []
        self.feed(html)
        self.close()
        need(not self.stack, "unclosed element")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        need(len(a) == len(attrs) and tag != "script", tag)
        if tag in "meta br link hr img input source wbr".split():
            return
        visible = (not self.stack or self.stack[-1][2]) and tag not in {"head", "style", "template"}
        visible = visible and not ("hidden" in a or a.get("aria-hidden") == "true" or
                                  re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", a.get("style", ""), re.I))
        key = a.get("id")
        if "data-screen" in a:
            need(tag == "li" and key is None, "timeline item")
            key = (a["data-screen"], a["class"])
            self.screens.append(key)
        if key is not None:
            need(key not in self.labels, "duplicate label")
            self.labels[key] = []
        self.stack.append((tag, key, visible))

    def handle_data(self, data):
        if self.stack and self.stack[-1][2]:
            self.body.append(data)
            for _, k, _ in self.stack:
                if k is not None:
                    self.labels[k].append(data)

    def handle_endtag(self, tag):
        need(self.stack and self.stack.pop()[0] == tag, tag)

    def text(self, key):
        need(key in self.labels, key)
        return " ".join(" ".join(self.labels[key]).split())


def check(html):
    expected = facts()
    page = Content(html)
    for key, n in expected.items():
        need(page.text(key) == str(n), key)
    timeline = [(str(i), "hint" if i <= 4 else "slot" if i == 7 else "idle") for i in range(1, 13)]
    need(page.screens == timeline, "screen order or labels")
    for key in timeline:
        need(page.text(key) == key[0], key)
    body = " ".join(" ".join(page.body).split())
    for label in ("30 Dec 2026 · 14:47:20–14:52:50 UTC", "45 Distinct names ranked",
                  "13 Had the activity hint", "12 Already picked by the original rule",
                  "0 New coins added by rotation", "12 of those 13 coins",
                  "Screen 1 had three first picks", "On screens 2–4, the only repeat",
                  "lost its hint on screen 5", "Only the second slot on screen 7",
                  "All five coins with the hint had already been picked on earlier screens",
                  "36 shortlist appearances", "12 first picks", "24 repeats", "at least two extra coins",
                  "The two outside the shortlist also ranked below the activity level of the coin in slot 2.",
                  "Both rules made the same picks", "12 screens had partial coverage",
                  "no Jupiter requests or trades",
                  "Comparing 8 with 12 cannot measure a gain from rotation"):
        need(label in body, label)
    return True


def challenge(html):
    """Reject a changed figure and a misplaced timeline marker at every position."""
    changes = []
    for key in facts():
        changes.append((rf'(<[^>]*\bid="{key}"[^>]*>)\s*\d+', r'\g<1>99'))
    for i in range(1, 13):
        changes.append((rf'(<li data-screen="{i}" class=")[^"]+', r'\g<1>wrong'))
    for before, after in changes:
        bad, n = re.subn(before, after, html)
        need(n == 1, before)
        try:
            check(bad)
        except ValueError:
            continue
        raise ValueError("altered value accepted")
    return len(changes)


if __name__ == "__main__":
    raw = PAGE.read_bytes()
    doc = raw.decode("utf-8")
    check(doc)
    print("PASS", facts(), sha256(raw).hexdigest(), "controls", challenge(doc))
