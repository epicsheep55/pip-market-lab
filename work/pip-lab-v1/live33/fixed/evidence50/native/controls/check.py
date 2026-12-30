"""Static comparison of isolated lab guards. Never load or invoke the study."""
import ast
from hashlib import sha256
from pathlib import Path


ROOT = Path(__file__).resolve().parents[3]
SOURCES = {
    "operator/trial03/core/limits.py": "17d03d7ffde33737f6d911cc6d08f207f347e2f776547dd8c6f6d231b05c54cb",
    "operator/trial03/data/select_preview.py": "355f917fdd44b66b73cfe0ae8a7a100e6f8b525c90657ff5ca9410f2b6ad8c12",
    "operator/trial03/data/entry_quotes.py": "08cef5231b4fbbdebe6643c7142e2fea2203b3968f40559f1b5070168e072107",
    "operator/trial03/data/route_preview.py": "efb59ee8a97730fb2a1f86523f0d325b05612c7df2c2865377ef5723eb5a958b",
    "operator/study/release.py": "4ef2fb93490a8146ff01aa888e874e2e776447c59146c37f109aaa6662a22897",
    "routing/control/dispatcher.py": "0cf3d80ac1f59472fdd3fc8836aae873f0e2cf7e9f754a34a50eab06a34f3af9",
}


def proof():
    checks = 0
    def check(condition):
        nonlocal checks
        if not condition:
            raise ValueError("lab guard changed")
        checks += 1

    files = {}
    for name, pin in SOURCES.items():
        data = (ROOT / name).read_bytes()
        check(sha256(data).hexdigest() == pin)
        files[Path(name).stem] = ast.parse(data)

    def verify(module, routine, *terms):
        node = files[module]
        for name in routine.split(".") if routine else ():
            node = next(item for item in node.body if getattr(item, "name", None) == name)
        text = ast.unparse(node)
        for term in terms:
            check(term in text)

    verify("limits", "", "MAX_ENTRY = Decimal('1.00')", "MIN_ENTRY = Decimal('0.50')")
    verify("limits", "balance_limits", "capital * Decimal('.05')", "capital * Decimal('.10')",
           "rounding=ROUND_CEILING", "rounding=ROUND_DOWN")
    verify("limits", "limits_for", "view.get('funded') is not True", "balance_limits(view['capital_exact'])")
    verify("entry_quotes", "enrich_quotes", "0 < plan.amount <= float(MAX_ENTRY)",
           "Decimal(str(plan.amount)) * 1000000", "units != int(units)")
    verify("select_preview", "disconnected", "watching is not True", "type(book.get('funded')) is not bool")
    verify("select_preview", "_reference", "book.get('reference_only') is True",
           "_number(amount, 0.5, 1.0)", "round(amount, 2) == amount")
    verify("select_preview", "reference_options", "proof is None", "disarmed() is True",
           "reference_usdc(c, proof, cycle=cycle", "raw == round(amount * 1000000)")
    verify("route_preview", "eligible", "canonical_pump_address(c) is True", "not migration_problem(c, now)")
    verify("release", "", "LAB = HERE.parent / 'trial02'", "'route': 'routing/control/dispatcher.py'",
           SOURCES["routing/control/dispatcher.py"], "risk_mode='fixed'", "risk_mode='balance_no_pause'")
    verify("release", "Attempt.guard", "REFERENCE['funded'] is False",
           "REFERENCE['cash'] == REFERENCE['equity'] == 10.0")
    verify("release", "Attempt.prepare", "500000 <= self.raw <= 1000000", "self.raw % 10000",
           "reference_options(REFERENCE", "route._preflight", "capture_deadline(")
    verify("release", "Attempt.valid", "self.plan == make_plan(self.c, REFERENCE)")
    verify("release", "Study.collect", "plan = make_plan(token, REFERENCE)",
           "target_8=amount(make_plan(token, EIGHT))")
    verify("dispatcher", "dispatch", "0.5 <= plan.amount <= float(MAX_ENTRY)",
           "round(plan.amount, 2) != plan.amount", "units != int(units)", "0.995 <= usdc <= 1.005")
    verify("dispatcher", "_leg", "_reference_check(reference_guard", "_preflight(client, c, usdc)",
           "order['slippageBps'] != '74'", "build['slippageBps'] != '75'")
    # Integer boundary examples for the pinned comparisons only. No route is constructed.
    for raw, expected in ((400000, False), (499999, False), (500000, True), (599999, False),
                          (600000, True), (600001, False), (1000000, True), (1000001, False)):
        check((500000 <= raw <= 1000000 and raw % 10000 == 0) is expected)
    return dict(checks=checks, reference_units=[500000, 1000000], step=10000,
                balance_target_bounds_at_eight=[400000, 800000],
                decision="40 cents fails the trial03 reference floor, study preparation and dispatcher. "
                         "60 cents fits their amount bounds. Neither amount has a BALANCE study path.",
                disproof="Positive exact micro-units can pass lower-level precision checks even when "
                         "the reference amount fails. The disconnected guard accepts either Boolean "
                         "funding state. The study requires the unfunded fixed $10 reference.",
                prerequisites="Exact independently bound profile and input, disarmed context, current rate "
                              "and migration evidence, local checks for both routes and same-plan review.",
                limits="The published study names trial02. Trial03 is a separate static comparison. "
                       "The $8 label supplies no request, priced amount or authority.")
