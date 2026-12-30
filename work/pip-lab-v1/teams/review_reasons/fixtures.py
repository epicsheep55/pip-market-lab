"""Explanatory examples only. No application import, environment, files, clock or network."""
import json
from decimal import Decimal as D
from itertools import combinations

VETO = {"RUG_GUARD", "MACRO_CHIEF"}
MUST = VETO | {"MIGRATION", "LIQUIDITY_WARDEN", "SNIPER_EXEC", "POSITION_SIZER",
               "EXIT_MANAGER", "DEV_WATCHER"}
ALL = MUST | {"X_SENTIMENT", "TG_SCANNER", "WHALE_TRACKER", "VOLUME_ANALYST"}


def review(yes, *, fault=False, verified=True, recovering=False):
    # Subset of scanner decisions. Every input represents a distinct named ballot.
    if fault:
        return "fault"
    if not VETO <= yes:
        return "veto"
    if len(yes) < 10:
        return "below quorum"
    if not MUST <= yes or not verified:
        return "required check"
    return "voters recovering" if recovering else "awaiting checks"


def fresh(age, limit):
    return 0 <= age <= limit


def notice_link(age, delay, *, unique=True, recognized=True):
    # For an otherwise valid explicit market ballot and cycle match only.
    return unique and recognized and 0 <= age < 86400 and 0 <= delay <= 120


def cost_example(rent):
    # Invented $8 at par, $50 per SOL, a 5,000-lamport buy fee and capped sell fee.
    debit, fee, sale_fee, reverse = map(D, ("0.40", "0.00025", "0.0025", "0.390"))
    cost = debit + fee + rent
    recovery = reverse - fee - sale_fee
    net = min(D("0.400"), D(".97") * debit, reverse) - sale_fee
    return (cost <= D(".80"), recovery >= debit * D(".95"), net > cost * D(".85"))


def unresolved(age, monotonic_left):
    # Applies only after an unresolved receipt lookup, even if never broadcast.
    return "poll while locked" if fresh(age, 180) and monotonic_left >= 0 else "stop while locked"


def exit_signal(mark, high, tier, remaining):
    # Per-unit cost basis is 100. Percentages are exact, with no price rounding.
    if mark <= 85:
        return "hard stop", remaining
    if tier and 10 * mark <= 9 * high:
        return "trail", remaining
    if (tier == 0 and mark >= 120) or (tier == 1 and mark >= 140):
        return "take profit", max(1, remaining // 2)
    return "hold", 0


def result():
    cases = {}

    def check(name, observed, expected):
        if observed != expected or name in cases:
            raise AssertionError((name, observed, expected))
        cases[name] = observed

    patterns = [set(row) for size in range(13) for row in combinations(sorted(ALL), size)]
    tens = [p for p in patterns if len(p) == 10]
    check("patterns", len(patterns), 4096)
    check("exactly ten", len(tens), 66)
    check("exactly ten satisfying mandatory votes", sum(review(p) == "awaiting checks" for p in tens), 6)
    check("all counts satisfying mandatory votes and quorum",
          sum(review(p) == "awaiting checks" for p in patterns), 11)
    check("ten with a veto", review(ALL - {"X_SENTIMENT", "RUG_GUARD"}), "veto")
    check("eleven missing holder stability", review(ALL - {"DEV_WATCHER"}), "required check")
    check("ten without price or pool votes", review(ALL - {"X_SENTIMENT", "TG_SCANNER"}), "awaiting checks")
    check("fault", review(ALL - {"TG_SCANNER"}, fault=True), "fault")
    check("nine including mandatory votes", review(MUST | {"TG_SCANNER"}), "below quorum")
    check("approved during voter recovery", review(ALL, recovering=True), "voters recovering")
    check("worker heartbeat skew", [-5 <= age <= 8 for age in (-6, -5, 0, 8, 9)],
          [False, True, True, True, False])
    for limit in (10, 12, 20, 30, 60, 90, 120, 600):
        check(f"ordinary age or interval boundary {limit}",
              [fresh(a, limit) for a in (-1, 0, limit, limit + .001)], [False, True, True, False])
    check("31s visible but outside entry clock", [fresh(31, 120), fresh(31, 30)], [True, False])
    check("notice link limits", [notice_link(0, 120), notice_link(86400, 120),
          notice_link(1, 121), notice_link(1, -1), notice_link(1, 10, unique=False),
          notice_link(1, 10, recognized=False)], [True, False, False, False, False, False])
    check("zero rent, size/recovery/stop", cost_example(D("0")), (True, True, True))
    check("ten cents rent, size/recovery/stop", cost_example(D(".10")), (True, True, False))
    check("equality at 85 percent blocks", D(".340") > D(".400") * D(".85"), False)
    check("equality at 95 percent allowed", D(".380") >= D(".400") * D(".95"), True)
    check("pending 180 seconds", unresolved(180, 0), "poll while locked")
    check("pending over limit", unresolved(180.001, 1), "stop while locked")
    check("elapsed clock exhausted", unresolved(179, -.001), "stop while locked")
    check("hard stop equality", exit_signal(85, 120, 1, 5), ("hard stop", 5))
    check("no trail before first sale", exit_signal(108, 120, 0, 5), ("hold", 0))
    check("first target odd quantity", exit_signal(120, 120, 0, 5), ("take profit", 2))
    check("trail equality after first sale", exit_signal(108, 120, 1, 3), ("trail", 3))
    check("trail before second target", exit_signal(144, 160, 1, 3), ("trail", 3))
    check("second target remaining units", exit_signal(140, 140, 1, 3), ("take profit", 1))
    check("single unit target can close", exit_signal(120, 120, 0, 1), ("take profit", 1))
    check("no third profit tier", exit_signal(180, 180, 2, 2), ("hold", 0))
    check("partial profit then full loss", D(".31") - D(".25") + D(".15") - D(".25"), D("-.04"))
    return {"scope": "Pure synthetic assertions. No app execution or market observations.",
            "assertions": len(cases), "results": cases}


if __name__ == "__main__":
    print(json.dumps(result(), indent=2, default=str))
