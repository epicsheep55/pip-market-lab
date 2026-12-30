"""UTC study dates through the transfer comparison. No price or trade files are read."""
from datetime import datetime, timezone
from hashlib import sha256
import json
from pathlib import Path


BASE = Path(__file__).resolve().parents[3]
SOURCES = {
    "Plan.md": "9ed9945f20a7fcc67ca2897007cb50d34526c136e218241f082e334fc9d4d082",
    "Freeze.json": "31a48aefb172039aa6f77c2d473c9c885425346024171987ef25bfe3192399d2",
    "Nominated.json": "76892f4d642fb866817a256cc2cdbb4511dd393448bf107dd4ba3d2a7616e0fe",
    "transfer/Plan.md": "fcdee982f199c2a978683d1f0277485b5326ad21d3b2d82018ea3f36be410945",
    "transfer/Sealed.json": "0423d4150da08632e965fca2a19a4640cd23ecc72f81978226ee9fa04521a217",
    "transfer/Receipt.json": "4d5f4f733c8659f12fce53b3226401b55c76320b462f76aefaa44a3d219b1315",
    "transfer/Agreement.json": "65e11b365f36229efd9872e13e23403a69754274f27168f1db558e6e3d1e34ec",
    "transfer/README.md": "c60d30e39383ebb1b5beba6254d61b30484acc35ac1b19e396d37a1729a5e1cd",
    "../teams/quantity_hold/Plan.md": "64d5e5042c73fe323eb961c568b81098ea50d4a29a6af5ae90ba9085b7e8eb6a",
    "../teams/quantity_hold/Freeze.json": "f3139ae4bfaaadafe54a1983d108fccc91857d0a9c37f904ecd7e4c1297e8e8d",
    "../teams/quantity_hold/Receipt.json": "03eba4e1876656982c9d6ef1336c747e29bea9b422178a260b3152fc6f029015",
    "../teams/quantity_hold/Coverage.json": "0ba84c630b6249c18f1ab5f31e0600badc503f066166a886b88447632791fb7a",
    "../teams/net_hold/Plan.md": "a4a42d0b8389cccb72407b2a324a8ab7f652cf3a1f972970f8d1621b5d3059f4",
    "../teams/net_hold/Freeze.json": "5988c8926452ce32e3227ed25319802f7c7391421cd55a601d9942beace87dfe",
    "../teams/net_hold/Receipt.json": "8e8539855deebefb69cf0a313154780e701d6bd6eb7b3103f6625c42c5e55bab",
    "../teams/net_hold/Coverage.json": "b4919d499cc98bdaf466f02b03e5cb288b4ee2baa300f2e5e1bc6091e3db00ee",
}
KU = "../teams/quantity_hold/"
BN = "../teams/net_hold/"
WARMUP = 168 * 3600
DAY = 24 * 3600


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _day(seconds):
    _require(type(seconds) is int and seconds % DAY == 0, "expected integer UTC midnight")
    return datetime.fromtimestamp(seconds, timezone.utc).date().isoformat()


def _load():
    meta = {}
    for name, pin in SOURCES.items():
        raw = (BASE / name).read_bytes()
        _require(sha256(raw).hexdigest() == pin, "changed calendar source " + name)
        if name.endswith(".json"):
            meta[name] = json.loads(raw)
    return meta


def _links(m):
    freeze = m["Freeze.json"]
    sealed = m["transfer/Sealed.json"]
    receipt = m["transfer/Receipt.json"]
    agreement = m["transfer/Agreement.json"]
    prior = m[BN+"Freeze.json"]["source"]
    _require(freeze["sources"]["progress50/Plan.md"] == SOURCES["Plan.md"]
             and m["Nominated.json"]["seal"] == SOURCES["Freeze.json"]
             and sealed["pinned"]["progress50/Freeze.json"] == SOURCES["Freeze.json"]
             and sealed["pinned"]["progress50/transfer/Plan.md"] == SOURCES["transfer/Plan.md"]
             and receipt["sealed"] == SOURCES["transfer/Sealed.json"]
             and agreement["match"] and agreement["own"] == SOURCES["transfer/Receipt.json"],
             "study seal mismatch")
    _require(m[KU+"Freeze.json"]["inputs"]["teams/quantity_hold/Plan.md"] == SOURCES[KU+"Plan.md"]
             and m[KU+"Receipt.json"]["outputs"]["Coverage.json"] == SOURCES[KU+"Coverage.json"]
             and m[KU+"Receipt.json"]["outputs"]["Signals.csv"] == freeze["sources"]["teams/quantity_hold/Signals.csv"]
             and m["Nominated.json"]["archive"] == receipt["sources"], "KuCoin metadata mismatch")
    _require(prior["teams/net_hold/Plan.md"] == SOURCES[BN+"Plan.md"]
             and m[BN+"Receipt.json"]["inputs"] == SOURCES[BN+"Freeze.json"]
             and m[BN+"Receipt.json"]["hashes"]["Coverage.json"] == SOURCES[BN+"Coverage.json"]
             and all(prior[name] == sealed["pinned"][name] for name in
                     ("inputs/majors.bin", "inputs/majors.json", "later_archive/Manifest.json")),
             "Binance metadata mismatch")


def _derive(m):
    _links(m)
    clock = m["transfer/Sealed.json"]["clock"]
    early, cutoff = clock["early"]
    shared, common_end = clock["shared_a"]
    _require(clock["shared_a"] == clock["shared_b"], "unmatched source dates")
    archive = m["transfer/Receipt.json"]["extra_archive"]
    ku = m[KU+"Coverage.json"]
    bn = m[BN+"Coverage.json"]
    original = ku["windows"]["all"]
    explore = bn["windows"]["explore"]
    extension = bn["windows"]["extension"]
    restart = ku["windows"]["third"]["start"]
    end = original["end_exclusive"]
    _require(early - WARMUP == archive["first"] == bn["first"]
             and archive["end_exclusive"] == bn["end_exclusive"] == common_end
             and cutoff == shared-WARMUP and ku["archive"] == [cutoff, end]
             and original["start"] == shared, "coverage or warmup mismatch")
    _require(explore["first"] <= cutoff < explore["end_exclusive"] == shared
             and extension["first"] == restart and extension["end_exclusive"] == common_end
             and ku["windows"]["third"]["end_exclusive"] == common_end
             and shared < restart-WARMUP < restart < common_end < end,
             "prior calendar or restart mismatch")
    _require((end - shared) == m["Nominated.json"]["times"] * 6 * 3600
             and explore["reviews"] * 6 * 3600 == shared - explore["first"], "review coverage mismatch")
    windows = []

    def record(source, start, finish, role, note):
        _require(start < finish, "empty or reversed period")
        windows.append(dict(source=source, start=_day(start), end=_day(finish), role=role, note=note))

    record("binance", archive["first"], early, "context", "First 168 hours for the early transfer account.")
    record("binance", early, cutoff, "used", "Early transfer outcomes stop before either shared warmup.")
    record("binance", explore["first"], shared, "used",
           "The earlier net_hold exploratory account included the July 2025 transfer gap.")
    record("binance", cutoff, shared, "context",
           "Shared warmup. This week also belonged to the earlier exploratory outcome period.")
    record("binance", shared, common_end, "used", "Shared transfer dates, the same calendar as KuCoin.")
    record("binance", restart-WARMUP, restart, "context", "Extension warmup inside the shared outcome dates.")
    record("binance", restart, common_end, "used", "Earlier four-month extension inside the shared comparison.")
    record("kucoin", cutoff, shared, "context", "First 168 hours for the initial and shared comparisons.")
    record("kucoin", shared, end, "used", "Full original account, including December 1 through 27.")
    record("kucoin", shared, common_end, "used", "Shared transfer dates through November 30.")
    record("kucoin", restart-WARMUP, restart, "context", "Restart warmup inside the original outcome period.")
    record("kucoin", restart, end, "used", "August balance reset on dates already covered by the full account.")
    return dict(windows=windows, warmup_hours=WARMUP // 3600,
                convention="UTC midnight, inclusive start and exclusive end.",
                overlap="A context week may also be a used outcome week in another account. Count each source date once.",
                transfer_gap_days=(shared-cutoff)//DAY, shared_days=(common_end-shared)//DAY,
                full_days=(end-shared)//DAY, restart_days=(end-restart)//DAY, early_days=(cutoff-early)//DAY)


def proof():
    return _derive(_load())


if __name__ == "__main__":
    print(json.dumps(proof(), indent=2))
