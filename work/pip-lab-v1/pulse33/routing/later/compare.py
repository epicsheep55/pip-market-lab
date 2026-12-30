"""After-the-fact comparison only. Neither reconstruction nor tests read operator results."""
import json
from datetime import datetime, timedelta, timezone
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
OBSERVED = (HERE/"Observed.json").read_bytes()
OPERATOR = (HERE.parents[1]/"operator"/"later"/"TimeMachine.json").read_bytes()
obs, saved = map(json.loads, (OBSERVED, OPERATOR))


def match(label, expected, actual):
    if expected != actual:
        raise ValueError(f"{label} differs")


def clock(hhmm):
    hour, minute = map(int, hhmm.split(":"))
    return f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}"


def december_utc(hhmm):
    local = datetime.fromisoformat(f"{choice['date']}T{hhmm}:00-05:00")
    return local.astimezone(timezone.utc)


choice = obs["selection"]
for field in ["date", "entry", "stop", "target"]:
    match(field, choice[field], saved["plan"][field])
match("bar", choice["slot"], saved["plan"]["entry_bar"])
match("time", clock(choice["close_et"]), saved["plan"]["entry_time"])
match("decision clock", december_utc(choice["close_et"]),
      datetime.fromisoformat(saved["first_decision_asof"]))
match("range", dict(high=float(choice["or_high"]), low=float(choice["or_low"]), minutes=15),
      saved["plan"]["opening_range"])
match("earlier sessions", choice["earlier_no_breakout"], saved["prior_no_trigger"])
match("omissions", [{"date": r["date"], "bars": r["bars"]} for r in choice["prior_omissions"]],
      saved["omitted"])
history = obs["history"]
match("prior count", choice["prior_full"], saved["history"]["sessions"])
for field, value in history["skill"].items():
    match(field, value, saved["history"][field])
trades = [dict(date=d, time=clock(c), entry=e, stop=s, target=t, outcome=o, R=r)
          for d, c, e, s, t, o, r in history["trades"]]
match("ordered history", trades, saved["history"]["trades"])
mc = obs["simulated_10000"]
expected = dict(pool_from=choice["first_full"], pool_to=choice["last_full"],
                pool_sessions=choice["prior_full"], replays=10000, seed=19, window=2,
                bars_left=obs["later"]["expected_bars"], until="15:55",
                p_target=mc["target"]/10000, p_stop=mc["stop"]/10000,
                p_neither=mc["close"]/10000, p_green=mc["green"]/10000,
                avg_R=mc["avg_R"], median_close=mc["median_close"],
                p5_close=mc["p5_close"], p95_close=mc["p95_close"])
for field, value in expected.items():
    match(field, value, saved["mc"][field])
later = obs["later"]
bar = december_utc(later["first_bar_start_et"])
slot = (bar - december_utc("09:30")) // timedelta(minutes=5)
match("later path", dict(bar=slot, bar_start_utc=bar.isoformat(),
                         bars_checked=slot-choice["slot"], outcome=later["outcome"],
                         high=float(later["first_bar_high"]), low=float(later["first_bar_low"]),
                         close=float(later["cutoff_close"])), saved["later_unseen_at_signal"])
match("orders", 0, saved["orders"])
match("eligible sales", 0, saved["eligible_sales"])
print(json.dumps({"observed_sha256": sha256(OBSERVED).hexdigest(),
                  "operator_sha256": sha256(OPERATOR).hexdigest(),
                  "ordered_prior_matches": len(trades), "simulation_checks": len(expected),
                  "entry_match": True, "outcome_match": True}, indent=2))
