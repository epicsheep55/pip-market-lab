"""Lead's reproducible checks. All histories are synthetic. Python 3.12 -B."""
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
import re
from runpy import run_path
from subprocess import run
import sys


ROOT = Path(__file__).resolve().parent
PINS = {
    "breadth": "6B5462EF8FCD40D59D810346EE4826F936BE537A146A0D825031A2C720E336B3",
    "concentration": "7DB847B13E1BC164845AB0EA48F0C21A960F23731DFDA6D68766129DADCDD642",
    "drawdown": "CAB357802111F2E347B075B1B7B0F0C551C04F672D22E1456D7FFE6972FDEA49",
    "extension": "59ED4F21C00ED5CFAFE2A66D00DE16FB721A42DF731EDE5C5C5E646E0A7B6569",
    "horizons": "D6FA808F9C306A5C5C3D20DF7B4036DBF9E6538321FF8E9B44AD81B0554B3ABB",
    "median_day": "BEDBF7DBBE59AC249926ACAC45BA6BCB7866E15BE513743DE5C666BE633B312E",
    "omit_jump": "C2C2F0BC76B419D8A067D871C3F910DC2E0A8B23C3F1728C626A50A72FC7E963",
    "peer_drop": "578CFF94A2FB777BA77DCA45FC29B3741802403A746A86F5E0791D00338C67AB",
}
NAMES = "BNB BTC ETH SOL TAO XRP ZEC".split()


def load_rules():
    rules = {}
    for name, digest in PINS.items():
        file = ROOT / name / "rule.py"
        assert sha256(file.read_bytes()).hexdigest().upper() == digest, name
        rules[name] = run_path(str(file))["choose"]
    return rules


def scenarios():
    # Name, replacement closes of the leader, peer changes and expected skips.
    yield "steady", {}, [], set()
    yield "large jump", {167: 1287}, [], {"extension", "concentration"}
    yield "smaller jump", {167: 1212}, [], {"concentration"}
    yield "trough", {50: 860}, [], {"drawdown", "omit_jump"}
    yield "weak start", {0: 1150}, [], {"horizons"}
    yield "tiny net gain", {0: 1166.5}, [], {"horizons", "omit_jump"}
    yield "four daily losses", {23: 1100, 47: 1080, 71: 1060, 95: 1040, 119: 1020}, [], {
        "median_day", "concentration"
    }
    yield "two peer losses", {}, [(167, 900)] * 2, {"peer_drop"}
    yield "earlier weak breadth", {}, [(119, 900)] * 3, {"breadth"}


def panel(own, other):
    prices = {name: [1000.0 + hour / 8 for hour in range(168)] for name in NAMES}
    prices[NAMES[0]] = [float(own.get(hour, 1000 + hour)) for hour in range(168)]
    for name, (index, value) in zip(NAMES[1:], other):
        prices[name][index] = float(value)
    return {name: tuple(series) for name, series in prices.items()}


def check_choices(rules):
    sys.path.insert(0, str(ROOT.parents[1] / "teams" / "quantity_hold"))
    from replay import features, rank
    decisions = {key: [] for key in rules}
    for title, own, other, skips in scenarios():
        history = panel(own, other)
        # All fixtures must be reachable by the original momentum branch.
        returns = {k: p[-1] / p[-25] - 1 for k, p in history.items()}
        assert sum(v > 0 for v in returns.values()) >= 5
        assert returns[NAMES[0]] > max(returns[k] for k in NAMES[1:])
        assert history[NAMES[0]][-1] > history[NAMES[0]][-7]
        assert rank({k: features(v) for k, v in history.items()})[:2] == (NAMES[0], "up")
        for name, choose in rules.items():
            actual = choose(history, NAMES[0])
            assert actual == (None if name in skips else NAMES[0]), (title, name)
            decisions[name].append(actual is not None)
    for regime in ("down", "neutral"):
        history = dict.fromkeys(NAMES, (1000.0,) * 168)
        kept = set()
        if regime == "down":
            history[NAMES[0]] = tuple(1000.0 + i for i in range(167)) + (1140.0,)
            kept = {"concentration", "drawdown", "median_day", "omit_jump"}
        else:
            for name in NAMES[:3]:
                history[name] = tuple(1000.0 + i for i in range(168))
        original, branch, _ = rank({k: features(v) for k, v in history.items()})
        assert branch == regime and original == (NAMES[0] if kept else None)
        for name, choose in rules.items():
            actual = choose(history, original)
            assert actual == (original if name in kept else None), (regime, name)
            decisions[name].append(actual is not None)
    pairs = list(combinations(decisions, 2))
    for a, b in pairs:
        assert decisions[a] != decisions[b], (a, b)
    print(f"{len(rules)} source hashes matched, {sum(map(len, decisions.values()))} decisions"
          f" matched, {len(pairs)} distinct filter pairs.")


def check_ledger():
    team = json.loads((ROOT / "Team.json").read_text(encoding="utf-8"))
    fields = set("id team title step done total unit measure result challenge next file".split())
    assert len(team) == 10
    assert {row["id"] for row in team} == set(PINS) | {"critic", "robustness"}
    for row in team:
        assert set(row) == fields and row["team"] == "robustness"
        assert 0 <= row["done"] <= row["total"]
        expected = "Review.md" if row["id"] == "robustness" else row["id"] + "/Note.md"
        assert row["file"] == expected and (ROOT / expected).is_file()
    links = 0
    for page in ROOT.rglob("*.md"):
        for relative in re.findall(r"\]\(([^)]+)\)", page.read_text(encoding="utf-8")):
            assert (page.parent / relative).is_file(), (page.name, relative)
            links += 1
    print(f"{len(team)} ledger entries and {links} local links verified.")


if __name__ == "__main__":
    assert sys.version_info[:2] == (3, 12) and __debug__
    check_choices(load_rules())
    if "--all" in sys.argv:
        for name in (*PINS, "critic"):
            print(name, flush=True)
            run([sys.executable, "-B", "test.py"], cwd=ROOT / name, check=True)
        run([sys.executable, "-B", "boundary.py"], cwd=ROOT / "peer_drop", check=True)
        check_ledger()
