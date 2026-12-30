# Pip · Market monitor

[Project overview](../../README.md) · [Architecture](../../docs/ARCHITECTURE.md) · [Demo](../../demo/index.html) · [Tests](tests/)

This is the public source edition of Pip’s Python application. It contains a Solana evaluation pipeline, an independent spot-market monitor and the implementation of a separate transaction-review layer. The normal command here runs a fictional ballot without loading network configuration. The public CLI refuses wallet setup, account access, recovery and swap authorization. Never enter trading credentials for a demo.

## Walk through a decision

Run these commands **from this directory**, using Python 3.12.

```sh
python main.py
python -m unittest tests.test_flip12_example tests.test_consensus tests.test_portfolio
```

The [first command](examples/flip12.py) evaluates two independent versions of a fictional candidate. Both use a supplied set of findings. The first obtains 10 YES votes and opens a paper position. The second changes the exit quote age to 90 seconds. It fails the critical checks. The first position has no observed sale, so the example never claims realized income.

The application groups its 12 voting roles into three areas.

| Research | Scanning | Execution planning |
| --- | --- | --- |
| Smart Money | Volume Flow | Size Calc |
| Dev Check | Liq Hunter | Sniper |
| Rug Filter · veto | TG Scanner | Exit Manager |
| X Sentiment | Migration | Risk Gate · veto |

A completed ballot needs ten YES votes, affirmative votes from both veto roles and no validation errors. The [worker pool](core/workers.py) tracks process health and completed votes separately. The [supervisor](core/supervisor.py) and [guardian](core/guardian.py) have no votes.

## Install the full Python application

In an isolated Python 3.12 virtual environment, install the [pinned dependencies](requirements.txt) and run a finite offline simulation.

```sh
python -m pip install -r requirements.txt
python main.py demo --json
python -m unittest discover -s tests -t . -p "test_*.py"
```

The simulation uses [fictional inputs](data/mock.py) through four cycles and writes to an ignored local `runtime/demo/` directory. The suite uses temporary locations and loopback HTTP. Run it serially. Full desktop coverage needs Windows, Tk and Node.js on PATH. The [integration test](tests/test_pipeline.py) checks two take-profit exits and a trailing stop. Source code for the optional dashboard is in [dashboard/web](dashboard/web/).

## Optional market monitor

The following commands start persistent local processes or contact third-party services. The offline examples above need none of them. Use a clean installation without account configuration.

| Command | Behavior |
| --- | --- |
| `python main.py web` | Start the market monitor and open its local UI. Public feed availability varies. |
| `python main.py health` | Print status counts. |
| `python main.py stop` | Request a stop and disarm the local research profile. |

The market monitor reads public spot prices. The launch scanner also evaluates Solana-specific evidence. Unavailable evidence can block a vote. Stock research runs separately in [the replay](../../replay/README.md). No broker login is needed.

## Engineering notes

- [Decision rules](docs/DESIGN.md), [evidence](docs/EVIDENCE.md), [reviewing rejected tokens](docs/SIGNAL_REVIEW.md)
- [Spot research](docs/spot-markets.md), [coverage](docs/spot-symbols.md), [market strategy](docs/MARKET.md)
- [Small-order constraints](docs/FOUR_CHECKS.md), [performance measurement](docs/PERFORMANCE.md), [benchmark assumptions](docs/BENCHMARK.md)
- [Original desktop controls](docs/OPERATIONS.md), [signing boundaries](docs/WALLET.md), [recovery and uptime](docs/UPTIME.md), [earlier verification notes](docs/VERIFICATION.md)

These historical desktop notes include configuration and operating details for the original implementation. The [public release boundaries](../../docs/RELEASE.md) take precedence. No private user settings, session records or credentials are bundled. This software has no independently established profitability.
