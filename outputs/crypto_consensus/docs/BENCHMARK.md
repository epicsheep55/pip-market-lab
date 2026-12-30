> **Design archive.** This describes the original desktop application. The [public build](../../../README.md) starts offline and blocks wallet access through its CLI. Configurations, historical counts and optional provider requirements may differ. Do not enter credentials for the demo.

# Reading the trading benchmark

[Open the comparison](http://127.0.0.1:8765/benchmark) · [Trading rules](DESIGN.md) · [Verification](VERIFICATION.md)

## What can be checked

[RGK’s public post](https://x.com/rgk_degen/status/2129535724789629262) describes 12 reviews, a 10-vote threshold, 105 trades over 72 hours and a claimed change from $1 to $40,937.09. [The two-bot clip](https://x.com/rugikkk/status/2125600749736411502) is a different example. Neither supplies a verified account history here. Pip has no independently reconciled set of deposits, withdrawals, losing trades, execution costs or closing balances for either claim. The original code is unavailable. The comparison uses the requested round number of 40,000×.

Pip uses twelve Python processes, each applying its own rule to shared evidence. It requires at least ten YES votes, including Rug Guard and Macro Chief. The supervisor has no vote. These rules are an independent implementation. They provide no evidence of a particular return. The [investor alert on AI and investment fraud](https://www.investor.gov/introduction-investing/general-resources/news-alerts/alerts-bulletins/investor-alerts/artificial-intelligence-fraud) explains why extraordinary social media claims warrant independent verification.

## How demanding is that result?

For a starting value of $8, the comparison value is **$320,000**. Over 105 completed trades, that means **$319,992 of net profit**, or **$3,047.54 per completed trade on average**. The average includes losses and costs.

| What is being calculated | Formula | 105 trades |
| --- | --- | ---: |
| Equal compounded net gain on the entire account | `40,000^(1 / trades) − 1` | 10.62% |
| Equal net gain on each position assuming exactly 10% of current equity on each trade | `account gain / 0.10` | 106.19% |
| Average net profit required with an $8 starting value | `8 × (40,000 − 1) / trades` | $3,047.54 |

The second row assumes the position grows with the account and each trade finishes before the next one starts. Pip’s net-balance profile caps every entry at 10% of the initial value rounded down to cents, including fees and rent. The ceiling on an $8 start stays at $0.80 even after a gain. It falls when current equity would put the trade over 10%. This makes the hypothetical compounding path a poor model for this wallet. Changing the slider has no effect on size, timing, trading votes or exits.

## Reading real results

- **First funded value** is the market value of managed USDC and SOL when the account was established. Exchange fees before funding reduce what arrives. The app has no exchange account history. Include those costs separately for end-to-end performance.
- **Realized result** is `1 + cumulative realized trading profit or loss / first funded value`. It uses settled sales, their share of entry cost, network charges, recorded rent effects and fees from confirmed failed transactions. A partial sale realizes only the sold portion. A loss can take the multiple below 1.
- **Unrealized change** is the rest of the marked trading result. It can include open positions and changes in the value of SOL or USDC. Wallet equity includes what remains in the managed account. Later deposits are excluded and external reductions are tracked separately.
- **Finalized swaps on record** counts up to 256 recent successful swaps. An entry, two partial sales and a final stop can appear as four swaps. A vote, quote, failed transaction or rejected order does not add a swap. The count differs from completed round trips.
- **Missing account data** displays dashes. Pending receipts, stale balances, a stale supervisor, inconsistent risk information or an unreconciled total suppress the result. An unverified status does not prove a wallet is locked. Check the foreground wallet directly.

## Prices after the market screen

The benchmark reads recorded public prices for the last 24 hours. It works without a funded wallet. A token qualifies on its first complete, fault-free review with at least seven of nine market votes and approvals from both Rug Guard and Macro Chief. The two vote counts show actual market votes and actual votes across all twelve agents. Orders still require ten votes and all execution checks.

- **Distinct reviews** counts verified live prices, including reviews that failed the screen. Repeated observations of the same token, pool and timestamp count once. Conflicting prices for that combination are excluded.
- **Tokens passing** counts each qualifying mint once in the available window. The eight most recent first matches appear in time order, newest first, regardless of later price changes.
- **With a later quote** counts qualifying tokens observed again in the original pool after the review, from 60 through 3,600 seconds after the initial price. A later negative vote still counts for price tracking. Each displayed change is the difference from the screening price divided by that price, expressed as a percentage. The times are the observed delays in minutes.

With a single later quote, first and last are the same. A missing sample means the scanner has no verified follow-up in that pool and time window. A token can disappear from the feed or change pools. Prices between samples are unknown. Gaps can bias the available observations. Quoted changes give no evidence of available trade size, execution, slippage, fees or realized profit.

The benchmark requests the read-only local `GET /api/observations` summary every minute. The server shares an encoded response for 55 seconds and reads up to four journal segments of 8 MiB each. **Partial history** warns when this bound may omit earlier records. Times use the browser’s local clock. **No recent scan** means scanner health could not be verified, even when saved prices remain available. An invalid or unavailable summary, or one older than two minutes, clears the results until the next verified refresh.

## Applying the Day Trader skill

The [Day Trader skill](https://github.com/Jakeschincariol/day-trader-skill) supplies a long-position exit calculation. The installed planner was checked offline using an entry of 100, a percentage stop of 15 and explicit target prices of 120 and 140. Both results gave a stop of 85 and a planned risk of 15. The reward-to-risk figures were 1.33 and 2.67. Pip applies these proportions to the remaining cost basis. Using a normalized value avoids rounding low-priced Solana tokens to stock-market cents.

| Stage | Remaining cost example | Planned risk of 15% | Hard stop value | Next target value |
| --- | ---: | ---: | ---: | ---: |
| Before the first sale | 100 | 15 | 85 | 120 |
| After selling half the units | 50 | 7.5 | 42.5 | 70 |
| After selling half the remainder | 25 | 3.75 | 21.25 | No further profit target |

Actual sale sizes use whole token base units. A 10% trailing stop becomes eligible after the first profit sale. It can trigger before the hard stop. Partial sales mean the target multiples apply to the portion sold. They cannot be added together as returns on a full position. Trigger prices do not guarantee execution or cap actual losses.

The skill’s stock brokerage, exchange hours and stock order routines remain separate. The dashboard uses the same percentage arithmetic offline. It never imports a broker into the wallet process. Live order handling stays with the independently checked Solana code. [Automated tests](../tests/test_benchmark.py) compare the dashboard levels with the wallet’s actual exit triggers and cover the public status checks.
