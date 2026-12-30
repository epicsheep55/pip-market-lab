# Building Pip with AI

The initial brief was to build a system with twelve roles, a ten-vote threshold and two risk vetoes. That gave the project a testable decision rule. It left a harder question open. How would we tell whether a promising result came from the signal, the market window or a fortunate assumption?

## An engineering decision worth walking through

A dashboard can show “12 online” while only a subset of workers has voted. A worker can be alive, processing a previous candidate or waiting for a slow dependency. Pip tracks the supervisor generation, worker identity and completed ballot separately. Read the [worker pool](../outputs/crypto_consensus/core/workers.py), [health checks](../outputs/crypto_consensus/core/health.py) and the [restart integration tests](../outputs/crypto_consensus/tests/test_guardian.py) together.

The restart test creates an isolated supervisor with fictional market inputs. It requires twelve distinct voter processes to finish a ballot. It then terminates its own supervisor, waits for a second generation and checks that all twelve workers voted again. Both generations must align on the run and cycle. The test also checks that the simulated installation remains disarmed.

A separate [test fixture](../outputs/crypto_consensus/tests/guardian_child.py) emits a single heartbeat and stops making progress. Keeping this fixture small helps isolate heartbeat expiry from the time it takes a newly spawned Python process to import the application on Windows.

## How the research loop worked

1. **Describe a failure.** For example, a strategy looks profitable before fees and loses money after including both transactions.
2. **Freeze an experiment.** Specify the selection time, permissible inputs, position size, benchmark, costs and the treatment of missing prices before scoring.
3. **Divide the work.** One contributor implements the rule. Another tries to find a counterexample. A separate reviewer reconstructs important numbers from the inputs.
4. **Test the alternative.** Compare the same dates and capital. Recalculate every later quantity after omitting a winner. Keep incomplete outcomes visible.
5. **Keep the failed case.** Give a change its own run and record what changed. A later improvement cannot retroactively rescue a failed original.

The [stock and crypto example](../replay/) packages this process into a small, reproducible exercise. Both invented signals look profitable before costs. Both fail after costs. The code explains exactly how much each round contributed.

## The role of the builder

I set the objective, chose the voting and risk constraints, asked for broader market coverage and directed changes after reviewing the results. AI agents helped explore alternatives, write implementation code and tests, identify contradictions, review the UI and reproduce calculations. This was an AI-assisted engineering project, with explicit rules for accepting evidence and changes.

The human-facing lesson is to separate development activity from market evidence. More research tasks do not create more observations. Passing a software test does not establish investment performance. For this repository, the result to inspect is the decision and its supporting evidence.
