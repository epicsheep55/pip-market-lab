"""Read-only audit of study one. Reads only the six seals, review, and two local pages."""
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
from html.parser import HTMLParser
from pathlib import Path
import json
import re

HERE = Path(__file__).resolve().parent
FIXED = HERE.parents[2]
STUDY = FIXED / "operator/study"
REVIEW = FIXED / "evidence50/closed/Reviewed.json"
ARMS = "ABBABAABABBA"
NAMES = {"A": "Order", "B": "Build"}
ORDERS = {(1, 2): ("A", 750000, "entry_route_refused"),
          (1, 3): ("A", 750000, "entry_wrong_pool"),
          (4, 3): ("A", 500000, "entry_response"),
          (7, 2): ("A", 750000, "entry_impact"),
          (10, 3): ("B", 500000, "entry_impact")}


def need(ok, field):
    if not ok:
        raise ValueError(str(field))


def read(path, digest):
    raw = path.read_bytes()
    need(sha256(raw).hexdigest() == digest, path.name)
    return json.loads(raw)


def study():
    seals = read(STUDY / "Seals.json", "c50f46ea333a05eefae11acc6513b00b66506d3d5d1f8cbd4c1b826e6d21b7c8")
    reviewed = read(REVIEW, "b10e511342043274b8a75dea1d08084f94f5b2880621bda1c5e5e4a77a084062")
    data = {name: read(STUDY / "one" / name, digest) for name, digest in seals.items()}
    reg, obs, detail = (data[key + ".json"] for key in ("Research", "Observations", "Detail"))
    profile = reg["profile"]
    need(profile["risk_mode"] == "fixed" and profile["reference_only"] is True and
         profile["equity"] == profile["cash"] == profile["budget"] == 10 and
         all(profile[k] is False for k in ("armed", "connected", "authorized", "funded")), "reference scope")
    need(reg["scheduled"] == list(ARMS) and reg["network_retries"] == 0, "schedule")
    cycles, requests, prev = [], [], "Research.json"
    for i in range(1, 4):
        name = f"Round{i}.json"
        block = data[name]
        need(block["previous"] == seals[prev] and block["halt"] is None and len(block["cycles"]) == 4, name)
        cycles.extend(block["cycles"])
        requests.extend(block["requests"])
        prev = name
    need(detail["terminal"] == seals[prev] and requests == detail["requests"], "dispatch chain")
    need(cycles == obs["cycles"] and reviewed["sha256"] == seals["Observations.json"], "study input")
    clocks = [datetime.fromtimestamp(t // 1000000, UTC).isoformat() for t in
              (cycles[0]["screen_us"], cycles[-1]["review_us"])]
    need(clocks == ["2026-12-30T14:35:46+00:00", "2026-12-30T14:41:17+00:00"], "UTC interval")
    need(Counter(x["kind"] for x in requests) == {"entry": 5, "price": 4}, "no reverse quote")
    need([(x["position"], x["slot"]) for x in requests if x["kind"] == "entry"] == list(ORDERS), "entries")
    need(detail["authorization"] is False and not detail["problems"] and not detail["halt"], "scope")
    seen, tally, counts, by_position = set(), Counter(), Counter(), []
    end = reg["start_us"]
    for pos, (cycle, screen, arm) in enumerate(zip(cycles, detail["screens"], ARMS, strict=True), 1):
        need(cycle["position"] == screen["position"] == pos and screen["health"]["state"] == "partial", pos)
        need(end <= cycle["screen_us"] <= cycle["review_us"] < reg["until_us"], "screen order")
        end = cycle["review_us"]
        need(len(cycle["rows"]) == 3, "three slots")
        states = Counter()
        for slot, row in enumerate(cycle["rows"], 1):
            need(row["slot"] == slot and row["selected"] is True and row["started"] is False, "slot")
            diag, dispatch = (detail[k][(pos-1)*3+slot-1] for k in ("diagnostics", "details"))
            need(all((x["position"], x["slot"]) == (pos, slot) for x in (diag, dispatch)), "row link")
            coin, attempt = row["coin"], row["attempt"]
            if coin in seen:
                state = "repeat"
            elif row["preflight"] is False:
                state = "safety_refused"
            else:
                state = "assigned"
                need(row["preflight"] is True and attempt["event"] == "entry_refused", "refusal")
                need((arm, row["amount"], attempt["reason"]) == ORDERS[pos, slot], "original reason")
                need((attempt["method"], attempt["bps"], attempt["amount"]) ==
                     (NAMES[arm].lower(), 74 if arm == "A" else 75, row["amount"]), "original method")
                counts[(pos-1)//4+1, arm, row["amount"]] += 1
            seen.add(coin)
            need(diag["reason"] == state and dispatch["measures"] is None, "diagnosis")
            need(dispatch["dispatches"] == int(state == "assigned") == int(attempt is not None), "dispatch")
            tally[arm, state] += 1
            states["preflight_blocked" if state == "safety_refused" else state] += 1
        by_position.append(states)
    need(len(seen) == 8 and tally == {("A", "repeat"): 13, ("B", "repeat"): 15,
         ("A", "safety_refused"): 1, ("B", "safety_refused"): 2,
         ("A", "assigned"): 4, ("B", "assigned"): 1}, "first occurrences")
    need(reviewed["assigned"] == 5 and not reviewed["breaches"] and not reviewed["unresolved_positions"],
         "review scope")
    need(reviewed["market"] == [1, 4] and reviewed["fresh_sales"] == [0, 100] and
         reviewed["verified_trades"] == reviewed["credit_added"] == 0 and
         all(reviewed[k] is False for k in ("market_reviewed", "application_evidence", "live_authority")), "credit")
    cells, decisions = {}, {}
    for rd in reviewed["rounds"]:
        for p in rd["positions"]:
            i = p["position"]-1
            need(p["arm"] == ARMS[i] and p["rows"] == by_position[i], "review slots")
        for g in rd["groups"]:
            key = (rd["round"], g["arm"], g["amount"])
            n = counts[key]
            need(g["assigned"] == g["counts"]["failure"] == len(g["decisions"]) == n, key)
            need(g["availability"] == ([0, n] if n else None) and not g["still_fresh"], key)
            cells[key] = n
            for d in g["decisions"]:
                need(d["gross_ratio"] is None and d["status"] == "failure" and d["reason"] == "entry_refused",
                     "no pair")
                decisions[d["position"], d["slot"]] = (key[1], key[2], d["first_code"])
    need(decisions == ORDERS and len(cells) == 10 and
         all(not (cells[r, a, size] and cells[r, "B", size]) for r, a, size in cells if a == "A"),
         "no common matched denominator")
    return cells, by_position


class Visible(HTMLParser):
    """Bind displayed text to its round, cell, position or unique element ID."""
    def __init__(self, html):
        super().__init__()
        self.stack, self.values, self.headers, self.rounds = [], {}, [], []
        self.feed(html)
        self.close()
        need(not self.stack, "unclosed tag")

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        need(tag != "script" and len(a) == len(attrs), "script or duplicate attribute")
        if tag in "meta br img link hr input wbr source".split():
            return
        seen = not self.stack or self.stack[-1][2]
        seen = seen and tag not in {"head", "template", "style"} and "hidden" not in a
        seen = seen and a.get("aria-hidden") != "true" and not re.search(
            r"display\s*:\s*none|visibility\s*:\s*hidden", a.get("style", ""), re.I)
        key = a.get("id", "body" if tag == "body" else None)
        r = next((n for t, n, _ in reversed(self.stack) if t == "section" and type(n) is int), None)
        if "data-round" in a:
            key = int(a["data-round"])
            self.rounds.append(key)
        if tag == "th":
            key = ("heading", r, len(self.headers))
            self.headers.append(key)
        if "data-position" in a:
            key = ("position", r, int(a["data-position"]))
        if tag == "td":
            key = (r, a["data-arm"], int(a["data-amount"]))
        if key is not None:
            need(key not in self.values, "duplicate " + str(key))
            self.values[key] = []
        self.stack.append((tag, key, seen))

    def handle_endtag(self, tag):
        need(self.stack and self.stack.pop()[0] == tag, "unbalanced " + tag)

    def handle_data(self, data):
        if self.stack and self.stack[-1][-1]:
            for _, key, _ in self.stack:
                if key is not None:
                    self.values[key].append(data)

    def __getitem__(self, key):
        return " ".join(" ".join(self.values[key]).split())


def contains(text, *phrases):
    for phrase in phrases:
        need(phrase in text, phrase)


def check_tables(page, cells, positions):
    need(page.rounds == [1, 2, 3], "round order")
    keys = [k for k in page.values if isinstance(k, tuple)]
    need([k for k in keys if isinstance(k[0], int)] == list(cells), "arm or amount order")
    need([page[k] for k in page.headers] == ["USDC", "Order", "Build", "0.50", "0.75"] * 2
         + ["USDC", "Order", "Build", "0.50"], "table headings")
    for key, n in cells.items():
        expected = (f"0/{n} 0 fresh at follow-up {n} failed · 0 late · 0 missing Buy refused {n}"
                    if n else "No assignments")
        need(page[key] == expected, (key, page[key]))
    labels = {"assigned": "Assigned", "preflight_blocked": "Preflight denied", "repeat": "Repeat"}
    need([k[2] for k in keys if k[0] == "position"] == list(range(1, 13)), "positions")
    for i, (arm, counts) in enumerate(zip(ARMS, positions, strict=True), 1):
        label = " · ".join(f"{v} {counts[k]}" for k, v in labels.items() if counts[k])
        need(page["position", (i-1)//4+1, i] == f"{i} · {NAMES[arm]} {label}", ("slot", i))


def check(comparison, eight_dollars):
    price, eight = Visible(comparison), Visible(eight_dollars)
    check_tables(price, *study())
    contains(price["summary"], "All 12 screens had partial discovery coverage.",
             "36 slots for 8 distinct coins.", "The study skipped 28 repeats.",
             "Safety checks stopped 3 coins before pricing.", "All 5 entry checks were refused",
             "4 with Order and 1 with Build.", "No reverse quote was requested.", "No transactions occurred.")
    contains(price["body"], "30 Dec 2026 · 14:35:46–14:41:17 UTC", "Order uses 0.74%", "Build uses 0.75%",
             "No fair ranking", "No round tested both methods at the same amount.",
             "The two 50¢ checks involved different coins in different rounds.",
             "The disconnected $10 reference study gives no price for the $8 plan.",
             "Two exceeded the price impact limit.", "One route was refused and one used the wrong pool.",
             "One check has no specific reason on record.", "None of the five results was late or missing.",
             "Market checks remain 1/4 and new paper sales remain 0/100.", "No trading permissions changed.")
    need("Synthetic example" not in price["body"], "study presented as artificial")
    need("pending" not in eight.values and "Pending" not in eight["body"], "stale pending comparison")
    for key, expected in {"market-count":"1/4", "sale-count":"0/100", "reference-amount":"50¢",
                          "eight-amount":"40¢", "example-minimum":"51.5¢", "example-net":"47.5¢",
                          "example-gap":"2.5¢", "example-flat":"54¢"}.items():
        need(eight[key] == expected, key)
    contains(eight["sizing"], "$10 assumed × 5% 50¢", "$8 equity × 5% 40¢")
    contains(eight["evidence"], "Earlier · 12 watch-only scans", "31 candidate reviews", "22 skipped", "9 failed",
             "No complete pair or entry")
    contains(eight["study"], "Closed · 12 reference screens", "All 5 entry checks in the separate $10 study were refused.",
             "No round tested both methods at the same amount.", "This adds no market checks or paper sales.")
    contains(eight["pilot"], "Separate $8 pilot", "Not started", "$8 free", "Reference quotes cannot carry over")
    return True


if __name__ == "__main__":
    pages = [(HERE.parent / (name + ".html")).read_bytes() for name in ("PriceComparison", "EightDollars")]
    check(*(raw.decode("utf-8") for raw in pages))
    print("PASS 12 partial screens, 36 slots, 8 distinct coins, 5 refusals, 10 cells",
          *(sha256(raw).hexdigest() for raw in pages))
