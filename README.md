# Pip Market Lab

**What should happen when 11 of 12 agents approve a trade, but one spots a risk?**

Pip is a Python research platform for studying market signals in crypto and equities. I built it with AI assistance to make each decision inspectable, from the first observation to the checks that can still block an order. The twelve voting agents are deterministic Python workers. AI assisted with design, implementation, test generation and independent review during development.

[Download the full project](https://github.com/epicsheep55/pip-market-lab/archive/refs/heads/main.zip) · [237 KB decision demo](https://github.com/epicsheep55/pip-market-lab/archive/5d47a8ed46e9fa8936c1a1bda425a7b104368e0b.zip) · [Architecture](docs/ARCHITECTURE.md) · [AI workflow](docs/AI_WORKFLOW.md) · [Research](work/README.md)

![Pip's offline decision replay shows 11 yes votes. The holder-concentration veto still blocks the decision.](docs/assets/decision-replay.png)

## Try it in one minute

1. Download and extract the **full project** to explore both dashboards, the engine, tests and research archive. The small ZIP contains just the decision replay and the stock and crypto example.
2. Open **`demo/index.html`** in a browser. Select **Rug Filter** to see how one risk check can stop an 11–1 vote.
3. Switch to **Passing vote**. Drag the quote age past 60 seconds. The decision still passed at the time of the vote, but its quote has expired.

The walkthrough uses fictional inputs. It works from disk with no server, keys, wallet or external requests. The 60-second cutoff belongs to this example.

## What the code demonstrates

| Engineering question | Where to look |
| --- | --- |
| How do you keep 12 workers observable? | [Worker pool](outputs/crypto_consensus/core/workers.py), [supervisor](outputs/crypto_consensus/core/supervisor.py) and [health reports](outputs/crypto_consensus/core/health.py) |
| What happens if one worker times out or sends a duplicate? | [Typed models](outputs/crypto_consensus/core/models.py) and [voting engine](outputs/crypto_consensus/core/voting_engine.py) |
| How can the scanner avoid repeating the same rejection? | [Review memory](outputs/crypto_consensus/data/review_memory.py) and [candidate pipeline](outputs/crypto_consensus/core/pipeline.py) |
| How can a passing vote still fail? | [Risk checks](outputs/crypto_consensus/agents/risk.py), [route validation](outputs/crypto_consensus/live/routes.py) and [preflight](outputs/crypto_consensus/live/preflight.py) |
| How do you avoid looking ahead in a simulation? | [Replay rules](replay/example.py) and [tests](replay/test_replay.py) |

### Verify the voting rule in the full project

```sh
python demo.py
python verify.py
```

The first command runs two versions of a fictional candidate through the actual ballot counter. The second checks all **4,096 complete YES/NO combinations**, malformed inputs and the four browser scenarios. Of the 79 patterns with at least ten YES votes, 23 contain a risk veto. Exactly 56 pass the complete ballot rule. That number has no predictive meaning for market behavior.

## Explore the Markets dashboard

In the full download, choose **Markets →** in the replay or open **`demo/markets.html`**. Select **VYRA** and **ORVEN**. Both have 10 YES votes. One hits a risk veto. The other becomes a research lead.

![Pip Markets showing 31 fictional assets. VYRA is vetoed while ORVEN is flagged for review.](docs/assets/markets.png)

Open **Teams** to inspect the nine voting teams and two price trackers. In **Signals**, change the cost from 0% to 0.50%. Four positive outcomes become two. One missed price and one pending observation stay out of the calculation.

The [dashboard renderer](outputs/crypto_consensus/dashboard/web/markets.js) reads [fictional data](demo/markets-fixture.js) from disk. This example uses the spot market checks, which differ from the Solana launch roles in the first screen. You can verify the example and its failure cases with `node demo/check-markets.cjs`. No package install is required.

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

## Explore the research

The [research index](work/README.md) links to the original study code. [Five runnable examples](docs/RESEARCH.md) cover signals, evidence freshness, transaction ordering, cost rounding and incomplete records. Start with this calculation if you want to see why even one unit can change a result.

```sh
python -B -I -S work/pip-lab-v1/progress50/execution/round25/fee_room/test.py
```

The [standalone research package](outputs/Pip-Research-Lab/research/README.md) also provides a small, portable edition of the older lab. It works with anonymous, in-memory inputs. The archive retains experiments that need separately sourced data. See [what is included](docs/RELEASE.md).

## Run the full pipeline

For the [Python application](outputs/crypto_consensus/), create an isolated Python 3.12 environment, then run the following commands from the repository root with that environment active.

```sh
cd outputs/crypto_consensus
python -m pip install -r requirements.txt
python main.py demo --json
python -m unittest discover -s tests -t . -p "test_*.py"
```

The four-cycle demo uses synthetic observations. The application suite includes Windows-specific checks and JavaScript dashboard tests, so use Windows with Node.js for full coverage. [The application guide](outputs/crypto_consensus/README.md) explains the optional public-data monitor. It is separate from the offline examples.

The public CLI blocks wallet operations and swap authorization. The underlying transaction modules are available for technical review. No trading keys, personal account records, raw provider datasets or wallet files are needed or included. Read the [release notes and attribution](docs/RELEASE.md) before exploring the desktop code.
