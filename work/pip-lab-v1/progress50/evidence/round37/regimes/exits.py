"""PIP-361. Compare declared historical calendars and amendments, never prices."""
from datetime import date
from hashlib import sha256
from pathlib import Path
import re


_ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "Plan.md": "9ed9945f20a7fcc67ca2897007cb50d34526c136e218241f082e334fc9d4d082",
    "transfer/Plan.md": "fcdee982f199c2a978683d1f0277485b5326ad21d3b2d82018ea3f36be410945",
    "affordable/Plan.md": "fd808770dce601cddbcb61debe526c2d94e2daae5e45455856d061758d93cb2a",
    "mix/Plan.md": "b8a42077231a0318739d06fefeb433271232bdd23598ce95c11c2c55da1d74bd",
    "support/Plan.md": "cc452a1fffa7270308b562a9b336d85dea473c16c88f7ce6c246833beeff7059",
    "timing/Plan.md": "0ce438f681e54773ee463ee53d1380b43d130ebe432663a5c1f446155995cf8a",
    "continuation/Plan.md": "b8eb685653aa86ac6fb14bdd700f8ba411c6be65bffb30272cc24be207a69afa",
}


def _plans():
    texts = {}
    for name, pin in SOURCES.items():
        path = _ROOT / name
        if path != path.resolve() or not path.is_relative_to(_ROOT):
            raise ValueError("Unexpected plan path")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != pin:
            raise ValueError("Recheck historical plan " + name)
        texts[name] = raw.decode("utf-8")
    return texts


def _require(plan, *phrases):
    if not all(phrase in plan for phrase in phrases):
        raise ValueError("Cannot verify the recorded calendar or change")


def _extract(text, pattern):
    hits = re.findall(pattern, text)
    if len(hits) != 1:
        raise ValueError("Missing or ambiguous historical window")
    dates = []
    for value in hits[0]:
        a, b, year = value.replace(",", "").split()
        month, day = (b, a) if a.isdigit() else (a, b)
        months = {"July": 7, "August": 8, "November": 11, "December": 12}
        dates.append(date(int(year), months[month], int(day)).toordinal())
    return dates


def _window(first, last):
    if first > last:
        raise ValueError("Reversed historical window")
    return set(range(first, last + 1))


def _dates(plans):
    # Inclusive UTC study dates. Warmups do not add decision dates.
    start, end, old_restart = _extract(plans["Plan.md"],
        r"over (\d+ August \d+) to (\d+ December \d+) inclusive, and separately from (\d+ August \d+) through")
    previous = _extract(plans["transfer/Plan.md"], r"(July \d+ \d+) through (July \d+ \d+) inclusive")
    comparison = _extract(plans["transfer/Plan.md"], r"(August \d+ \d+) through (November \d+ \d+) inclusive")
    early, last, later, finish, restart = _extract(plans["affordable/Plan.md"],
        r"Early is (July .*?) through (July .*?) inclusive\. Later is (August .*?) through "
        r"(December .*?) inclusive, with a separate diagnostic restart on (August .*?)\.")
    support = _extract(plans["support/Plan.md"],
        r"overlapping (August .*?) restart\..*?Earlier dates span (July .*?) to (July .*?) "
        r"and later dates (August .*?) to (December \d+, \d+), inclusive UTC")
    if support != [restart, early, last, later, finish] or old_restart != restart:
        raise ValueError("Selection calendars disagree")
    _require(plans["timing/Plan.md"], "restart is fully inside the later window")
    _require(plans["continuation/Plan.md"], "original [three windows](../support/Plan.md)",
             "Binance archive", "its August restart use the KuCoin archive")
    exposed = _window(*previous) | _window(start, end)
    return {
        "earlier": _window(early, last),
        "later": _window(later, finish),
        "restart": _window(restart, finish),
    }, exposed, _window(*comparison)


def proof():
    plans = _plans()
    windows, exposed, direct = _dates(plans)
    _require(plans["affordable/Plan.md"], "new hypotheses after observing",
             "most recent completed close would fail sizing",
             "asset of the last completed sale", "unchanged weekly filter")
    _require(plans["mix/Plan.md"], "were already scored", "fixed across time",
             "August 1, 2025 through December 27, 2026", "28 different rule labels")
    _require(plans["support/Plan.md"], "fixed combinations failed the added-cost test",
             "eight alternative selectors", "at least two methods naming it",
             "Ties and fewer than two agreeing mean no purchase")
    _require(plans["timing/Plan.md"], "after seeing the [combined results]",
             "same UTC hour in the same UTC decision month")
    _require(plans["continuation/Plan.md"], "were already visible", "ZEC was a much stronger hold",
             "column **plurality**",
             "close from the hour starting S−2h", "another 24h only if",
             "strictly exceeds the original purchase debit and every previous renewal estimate",
             "S+24h is strictly before the exclusive end", "85% of the adjusted buying price")
    dates = set.union(*windows.values())
    return {
        "changes": [
            "After losses and concentration in the weekly test, affordability tested skipping names that failed sizing at the prior close, excluding the last sold asset until another settled, and both together. The weekly filter stayed fixed.",
            "After the fixed mix of 28 scored rules failed the added-cost test, confirmation required another selector to agree with the weekly pick. Plurality used weekly plus eight selectors on shared prices, requiring a unique leader with at least two votes.",
            "The timing comparison reused combined purchases against other days for the same coin, UTC hour and month. That comparison and the stronger ZEC hold were visible before the exit change.",
            "Continuation kept plurality nominations and the 15% stop. One hour before each scheduled exit it used the last completed close to extend 24 hours only if net estimated proceeds beat both the original debit and all prior renewal estimates and the new exit fit the window.",
        ],
        "calendars_utc_inclusive": {
            key: dict(start=date.fromordinal(min(days)).isoformat(),
                      end=date.fromordinal(max(days)).isoformat(),
                      days=len(days), previously_exposed_days=len(days & exposed))
            for key, days in windows.items()
        },
        "distinct_study_days": len(dates),
        "restart_days_inside_later": len(windows["restart"] & windows["later"]),
        "direct_archive_comparison_days_inside_later": len(direct & windows["later"]),
        "direct_archive_comparison_end": date.fromordinal(max(direct)).isoformat(),
        "new_decision_dates": len(dates - exposed),
        "limit": "The transfer study had used the earlier calendar. The original study had used the full later calendar. All three revisions reused those dates. This counts study days, excluding warmups, and gives no unseen replication.",
    }
