# Pip research archive

This standalone Python edition shows how Pip tests a market hypothesis using closed price bars, independent checks and explicit costs. It includes synthetic examples only. All calculations run in memory using the Python standard library. The archive contains no observation files, recorded outcomes, external software or connection settings.

## Run the smoke checks

Use Python 3.12 from the directory containing `research/`.

```sh
python -B -I -S research/smoke.py -v
```

The command runs twelve test cases covering incomplete bars, history cutoffs, simultaneous price boundaries, invalid samples, duplicate ballots, launch conservation, depth resets, rounding, partial price paths, timing and mismatched units. Success ends with `OK`. Tests do not create files or contact any service.

## Start with a fictional price window

From the same parent directory, this example compares a closed bar with the prior three highs and their average volume. Times are arbitrary UTC seconds divisible by the interval.

```python
from research.day_bridge import market_read, validate_bars

bars = validate_bars([
    (300, 100, 101, 99, 100, 2),
    (600, 100, 101, 99, 100, 2),
    (900, 100, 101, 99, 100, 2),
    (1200, 100, 103, 99, 102, 3),
], 300)
assert market_read(bars, 1500)["setup"]["trigger"]
assert market_read(bars, 1499)["setup"] is None
```

## Read the implementation

| Module | Research question |
|---|---|
| [day_bridge.py](day_bridge.py) and [units.py](units.py) | Was the setup observable at the cutoff? How often did a complete earlier hour contain a similar event? |
| [cost_floor.py](cost_floor.py) | How do setup costs, reserves and conservative rounding affect the minimum proceeds? All cost assumptions come from the caller. |
| [launch_allocation.py](launch_allocation.py) | Does normalized issuance balance with retained and distributed units after authority revocation? |
| [pool_stability.py](pool_stability.py) | Did liquidity recover after a drawdown? Closely spaced updates still count against the drawdown limit. |
| [schema.py](schema.py) and [policy.py](policy.py) | How do replacement checks affect a fixed ballot when some evidence is missing? |
| [report.py](report.py), [ledger.py](ledger.py) and [render.py](render.py) | Which observations overlap, have a usable endpoint, or have enough evidence for a cost estimate? |

## What changed for publication

- The replay uses local calculations and a seeded standard-library sampler. An optional `draw_index(n)` callback must return an integer from zero through `n - 1`. The simulation uses prior, complete hours and applies the lower boundary first when both boundaries occur within a bar. It does not load installed modules or promise identical draws to an earlier engine.
- Short aliases and typed inputs replace provider messages. The launch and depth calculations assume that the caller has already established identity, timing and provenance. They cannot authenticate a transaction. The [tests](smoke.py) demonstrate these checks using invented events.
- Cost schedules and normalized fractions replace fixed account assumptions. A later mark can support a hypothetical price comparison even if intermediate bars are missing. It cannot establish a sale. Missing cost inputs leave net performance unknown.
- Summary functions return aggregate counts and derived statistics. Supply optional `report.Evidence` by market and cycle to test the comparison rule. Missing checks remain unresolved. No historical reports or recorded observations are reproduced.

The tests establish behavior on the included fixtures. They provide no evidence of profitability or execution.
