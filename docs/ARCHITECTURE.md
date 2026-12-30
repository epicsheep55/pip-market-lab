# Following a decision through Pip

Pip answers two separate questions. Does the evidence support a candidate? Could a specific order still satisfy its limits? A YES to the first question can be followed by a refusal at the second.

```mermaid
flowchart TD
    A["Feeds or fictional fixtures"] --> B["Normalize a timed candidate"]
    B --> C["Select candidates and suppress stale repeats"]
    C --> D["12 specialist evaluations"]
    D --> E{"Valid ballot, at least 10 YES and both vetoes clear?"}
    E -->|No| H["Explain the hold"]
    E -->|Yes| F["Check quote freshness, depth, fees and limits"]
    F -->|Fails| H
    F -->|Paper example| G["Simulated portfolio and exits"]
    H --> I["Decision history and dashboard"]
    G --> I
    J["Supervisor and guardian"] -.-> D
```

The diagram summarizes the research flow. The [offline walkthrough](../demo/) illustrates the tally and a single freshness rule with invented inputs. It has no connection to the scanner. The [Python demo](../outputs/crypto_consensus/data/mock.py) drives the real pipeline with a different synthetic sequence.

## 1. What data could the system know?

The [candidate model](../outputs/crypto_consensus/core/models.py) attaches timestamps and optional values to market, holder, liquidity and route evidence. The [pipeline](../outputs/crypto_consensus/core/pipeline.py) schedules further checks and the [review memory](../outputs/crypto_consensus/data/review_memory.py) distinguishes repeat problems from changed market conditions. A missing price is a gap in the evidence. Calling it a sale at the last quoted price would invent a result.

## 2. Which decisions are valid?

[Registration](../outputs/crypto_consensus/agents/registry.py) fixes the voter names. [Async evaluation and tally](../outputs/crypto_consensus/core/voting_engine.py) are separate, so a test can feed the tally all 4,096 possible complete binary ballots. Each vote must contain the expected name, a YES or NO, integer confidence and a nonempty reason. Missing, duplicate, malformed and unrecognized ballots cannot pass. A timeout can introduce a fault even when the other workers agree.

There are 79 patterns with at least ten YES votes. Fix both risk roles at YES, then choose eight, nine or ten supporters from the remaining ten. This leaves 45 + 10 + 1 = **56 passing patterns**. The 23 other high-scoring patterns fail at least one veto. The [verification script](../verify.py) checks this exhaustively, then feeds the four visual examples to the same Python counter. These counts describe logical combinations. They cannot estimate approval rates in a market.

## 3. What could go wrong after the vote?

A route can go stale while workers complete other checks. A shallow return route can also make a nominally attractive entry impossible to exit at the expected price. A small fixed charge may consume the gain on a tiny position. The original implementation separates [route validation](../outputs/crypto_consensus/live/routes.py), [preflight](../outputs/crypto_consensus/live/preflight.py), [accounting](../outputs/crypto_consensus/core/portfolio.py) and [receipt handling](../outputs/crypto_consensus/live/ledger.py).

The public entry point blocks the wallet workflow. Code in the `live` package is retained for inspection and isolated testing. A command-line restriction cannot make arbitrary library calls safe. Do not use this repository to manage funds.

## 4. How do you evaluate the idea?

[The research example](../replay/example.py) draws a line between the data used for selection and the prices used to value the trade. It uses exact fractions, charges both legs and reruns later rounds after omitting the best round. [Tests](../replay/test_replay.py) make it possible to change future prices and check the selection. A backtest with a profitable headline deserves examination of costs, chronology, concentration and missing exits.

## 5. Where do AI and concurrency fit?

AI helped prototype alternatives, write tests, review assumptions and challenge results. At runtime the roles evaluate explicit rules. They can share data sources, so the number of YES votes is neither a measured probability nor proof of statistical independence. Worker liveness, completed votes, portfolio events and research conclusions have separate meanings. [Worker management](../outputs/crypto_consensus/core/workers.py) and [health reporting](../outputs/crypto_consensus/core/health.py) expose that distinction.
