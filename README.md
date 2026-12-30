# Pip Market Lab

**What should happen when 11 of 12 agents approve a trade, but one spots a risk?**

Pip is a Python research platform for studying market signals in crypto and equities. I built it with AI assistance to make each decision inspectable, from the first observation to the checks that can still block an order. The twelve voting agents are deterministic Python workers. AI assisted with design, implementation, test generation and independent review during development.

[Download the project](https://github.com/epicsheep55/pip-market-lab/archive/refs/heads/main.zip) · [Decision demo](demo/) · [Stock and crypto replay](replay/README.md)

![Pip's offline decision replay shows 11 yes votes. The holder-concentration veto still blocks the decision.](docs/assets/decision-replay.png)

## Try it in one minute

1. Download and extract the ZIP, or clone the repository.
2. Open **`demo/index.html`** in a browser. Select **Rug Filter** to see how one risk check can stop an 11–1 vote.
3. Switch to **Passing vote**. Drag the quote age past 60 seconds. The decision still passed at the time of the vote, but its quote has expired.

The walkthrough uses fictional inputs. It works from disk with no server, keys, wallet or external requests. The 60-second cutoff belongs to this example.

## Reproduce an experiment

From the repository root, use Python 3.12. These commands need only the standard library.

```sh
python -m replay --details
python -m unittest replay.test_replay
```

The replay ranks fictional funds by their worst joint day and tests a price breakout with a volume filter on a fictional crypto asset. It freezes the selection before the entry price is available. Each sale changes the amount available for the next round.

| Fictional experiment | Starting cash | Before costs | After costs | After costs without best round |
| --- | ---: | ---: | ---: | ---: |
| Stock pair | $1,000.00 | $1,011.88 | $991.82 | $980.09 |
| Crypto breakout | $8.0000 | $8.0359 | $7.9796 | $7.9463 |

Both gross gains disappear after the modeled costs. Removing the best round means sitting it out and recomputing later positions. Subtracting its profit would leave later sizes wrong. See the [rules and assumptions](replay/README.md) and [exact arithmetic](replay/example.py).

These are constructed teaching cases. They establish no historical return, executable price or prospect of profit.
