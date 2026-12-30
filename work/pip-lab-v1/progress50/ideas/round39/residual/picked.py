"""Decision-weighted attribution using recorded net proceeds, without constructing fills."""
from dataclasses import dataclass
from decimal import Decimal, localcontext
from fractions import Fraction as Q

COINS = "BNB BTC ETH SOL TAO XRP ZEC".split()
STATUSES = {"ok", "close", "open", "missing", "unresolved"}
COUNTS = ("picks eligible close open missing_pick unresolved_pick missing_terms "
          "unresolved_terms blocked no_peer none_fit refused_with_peers matched matched_peers "
          "peer_wins peer_ties peer_losses cash_wins cash_ties cash_losses").split()
MEASURES = "picked_mean peer_mean gap_sum gap_mean".split()


@dataclass(frozen=True)
class Decision:
    picked: str
    status: str
    missing: int
    unresolved: int
    peers: int
    picked_net: Q | None
    peer_mean: Q | None

    @property
    def blocked(self):
        return bool(self.missing or self.unresolved)


def decision(picked, terms):
    assert picked in COINS and set(terms) <= set(COINS)
    status = {s: terms[s]["status"] if s in terms else "missing" for s in COINS}
    assert set(status.values()) <= STATUSES
    missing = sum(v == "missing" for v in status.values())
    unresolved = sum(v == "unresolved" for v in status.values())
    net = {}
    for s, state in status.items():
        if state == "ok":
            r = terms[s]
            gain = Q(r["net"])
            assert Q(r["credit"]) - Q(r["debit"]) == gain
            assert Q("0.42") < Q(r["debit"]) <= Q("0.62")
            net[s] = gain
    benchmark = None
    if not (missing or unresolved) and picked in net and len(net) > 1:
        benchmark = sum(v for s, v in net.items() if s != picked) / (len(net) - 1)
    return Decision(picked, status[picked], missing, unresolved, len(net)-int(picked in net),
                    net.get(picked), benchmark)


def summarize(events):
    matched = [e for e in events if e.peer_mean is not None]
    eligible = sum(e.status == "ok" for e in events)
    refusals = [sum(e.status == s for e in events) for s in ("close", "open", "missing", "unresolved")]
    blocked = sum(e.blocked for e in events)
    no_peer = sum(e.status == "ok" and not e.blocked and e.peer_mean is None for e in events)
    none_fit = sum(not e.blocked and e.status != "ok" and not e.peers for e in events)
    refused_with_peers = sum(not e.blocked and e.status != "ok" and e.peers > 0 for e in events)
    assert len(events) == blocked + no_peer + none_fit + refused_with_peers + len(matched)
    assert len(events) == eligible + sum(refusals)
    assert eligible == no_peer + len(matched) + sum(e.blocked and e.status == "ok" for e in events)
    counts = [len(events), eligible, *refusals, sum(e.missing for e in events),
              sum(e.unresolved for e in events), blocked, no_peer, none_fit, refused_with_peers,
              len(matched), sum(e.peers for e in matched),
              sum(e.picked_net > e.peer_mean for e in matched),
              sum(e.picked_net == e.peer_mean for e in matched),
              sum(e.picked_net < e.peer_mean for e in matched),
              sum(e.picked_net > 0 for e in matched), sum(e.picked_net == 0 for e in matched),
              sum(e.picked_net < 0 for e in matched)]
    result = dict(zip(COUNTS, counts, strict=True))
    values = [None] * len(MEASURES)
    if matched and not blocked:
        n = len(matched)
        x = sum(e.picked_net for e in matched)
        y = sum(e.peer_mean for e in matched)
        values = [x/n, y/n, x-y, (x-y)/n]
    result.update(zip(MEASURES, values, strict=True))
    return result


def attribute(events):
    total = summarize(events)
    omitted = summarize([e for e in events if e.picked != "ZEC"])
    by_name = {s: summarize([e for e in events if e.picked == s]) for s in COINS}
    for field in COUNTS:
        assert total[field] == sum(v[field] for v in by_name.values())
        assert total[field] == omitted[field] + by_name["ZEC"][field]
    for row in by_name.values():
        row["contribution"] = None
        if total["gap_mean"] is not None:
            row["contribution"] = (row["gap_sum"] or Q(0)) / total["matched"]
    if total["gap_mean"] is not None:
        assert total["gap_mean"] == sum(row["contribution"] for row in by_name.values())
        assert total["gap_sum"] == (omitted["gap_sum"] or Q(0)) + (by_name["ZEC"]["gap_sum"] or Q(0))
    return by_name, total, omitted


def display(value):
    if value is None:
        return ""
    if isinstance(value, Q):
        with localcontext() as ctx:
            ctx.prec = 48
            return format(Decimal(value.numerator) / Decimal(value.denominator), ".15f")
    return value
