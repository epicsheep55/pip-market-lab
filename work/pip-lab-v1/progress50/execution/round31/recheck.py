"""Run the ten local synthetic checks and compare both immutable reports."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
APP = HERE.parents[4] / "outputs" / "crypto_consensus"
SCOPES = {
    "execution": ("Matched-market cash intervals and independently bounded debit inputs", 8280),
    "setup_cost": ("Reference substitution, profile retention and forced declines", 6),
    "cash_cap": ("Isolated planner, original capital, balance and fixed controls", 57),
    "stop_gap": ("Tier thresholds, adverse conditions and absent inputs", 72),
    "exact_units": ("Raw USDC size and exact input matching on both legs", 196),
    "repeat_asset": ("State restrictions before and after sizing", 23),
    "lot_floor": ("Conditional funded preview eligibility and ordinary request route", 531),
    "quote_guard": ("Changed account, conversion binding, quote expiry and identity", 31),
    "fee_room": ("Nominal reserve and necessary all-in bounds at parity", 48),
    "critic": ("Independent integer and rational scenarios and invalid-input probes", 120),
}
PUBLIC = (
    "agents/common.py", "agents/proof.py", "agents/risk.py", "agents/strength.py",
    "agents/trade.py", "core/limits.py", "core/models.py", "core/pipeline.py",
    "data/entry_quotes.py", "data/market_checks.py", "data/route_preview.py",
    "live/admission.py", "live/book.py", "live/orders.py", "live/preflight.py",
    "live/session.py", "live/watch.py",
)


def digest(path):
    if path.resolve(strict=True) != path:
        raise ValueError("unexpected path")
    return sha256(path.read_bytes()).hexdigest()


def encoded(obj):
    return (json.dumps(obj, ensure_ascii=True, allow_nan=False, sort_keys=True,
                       indent=2) + "\n").encode("ascii")


def run():
    if (sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not sys.flags.no_site
            or not sys.dont_write_bytecode or not __debug__):
        raise SystemExit("Python 3.12 -B -I -S required, with assertions enabled")
    if sys.argv[1:] not in ([], ["--record"], ["--check-only"]):
        raise SystemExit("usage: recheck.py [--record|--check-only]")
    papers = (HERE / "Comparison.json", HERE / "Team.json")
    if "--record" in sys.argv and any(p.exists() for p in papers):
        raise SystemExit("preserve existing results")
    before = {name: digest(APP / name) for name in PUBLIC}
    people = []
    for worker, (scope, count) in SCOPES.items():
        folder = HERE if worker == "execution" else HERE / worker
        script = folder / "test.py"
        result = subprocess.check_output(
            [sys.executable, "-B", "-I", "-S", str(script)], cwd=folder,
            text=True, encoding="utf-8", timeout=60).strip()
        if worker == "critic":
            result = json.loads(result)
            assert result == json.loads((folder / "Counts.json").read_text("utf-8-sig"))
            assert result["passed"] == count and not result["failed"]
        if worker != "execution":
            assert (folder / "Note.md").is_file()
        people.append(dict(name=worker, scope=scope, script=script.relative_to(HERE).as_posix(),
                           checks=count, passed=True, output=result))
        print(f"{worker} passed ({count})")
    report = encoded(runpy.run_path(str(HERE / "comparison.py"))["comparison"]())
    assert before == {name: digest(APP / name) for name in PUBLIC}
    pins = {p.relative_to(HERE).as_posix(): digest(p)
            for p in sorted(HERE.rglob("*.py"))}
    team = encoded(dict(study="PIP-341", contributors=len(people), owners=people,
                        counts_overlap=True, synthetic_only=True, public_observations=0,
                        approvals=0, forward_trades=0, source_sha256=before,
                        research_sha256=pins, comparison_sha256=sha256(report).hexdigest()))
    for path, content in zip(papers, (report, team), strict=True):
        if "--record" in sys.argv:
            with path.open("xb") as file:
                file.write(content)
        if "--check-only" not in sys.argv and path.read_bytes() != content:
            raise SystemExit(f"unexpected change in {path.name}")
        print(path.name, sha256(content).hexdigest())


if __name__ == "__main__":
    run()
