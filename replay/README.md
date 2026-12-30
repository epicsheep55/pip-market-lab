# Can a gross win survive two checks?

This new offline example uses invented prices and fees. Run it from the repository root with Python 3.12 and the standard library.

```sh
python -m replay
python -m replay --details
python -m unittest replay.test_replay
```

Both examples beat idle cash before fees. Charging both sides or sitting out the largest gross win reverses the result independently. The table shows **final cash in dollars**.

| Example | Idle cash | Gross | After costs | Gross without best | Net without best |
|---|---:|---:|---:|---:|---:|
| Stocks | 1,000.0000 | 1,011.8805 | 991.8186 | 994.9661 | 980.0855 |
| Crypto | 8.0000 | 8.0359 | 7.9796 | 7.9880 | 7.9463 |

## Inspect the decision

Each round has six consecutive slots. Only the first four completed bars reach the selector. Entry occurs on the fifth close and liquidation on the sixth. Missing assets, invalid prices and gaps stop the replay.

- **Stocks** adapts the joint worst-day ranking from `work/pip-lab-v1/pulse33/ideas/simulate.py`. Of three fictional funds, choose the pair with the least severe worst combined decline over three changes. Ties favor the first pair. The example shortens the original four-of-nine, 252-change rule. Split the available balance equally after reserving $1 plus 0.05% per fund per side.
- **Crypto** adapts the breakout and volume checks from `outputs/Pip-Research-Lab/research/day_bridge.py` and `policy.py`. The fourth close must exceed the previous three highs with at least 1.5 times their average volume. Round three stays in cash despite a later 30% rise. Its volume was 149 against a threshold of 150. Allocate 10% of available cash including the entry charge. Each side costs $0.005 plus 0.25%.

The [implementation](example.py) keeps exact fractions until display. Costs reduce the principal available at entry. After each exit, the next round uses the resulting cash. The omission test identifies the best gross round **with hindsight**, keeps its capital in cash, and recomputes every subsequent position. Simply subtracting the winning round would leave the later quantities wrong.

These short, deliberately constructed examples assume fractional fills and zero interest. They illustrate two failure modes. They provide no historical performance, liquidity evidence, or forecast. The original research modules remain separate so the demo needs no installed scanner, network, or stored observations.
