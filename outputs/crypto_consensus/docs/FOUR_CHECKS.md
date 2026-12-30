# Can Pip reach 10/12 with a small wallet?

**Yes in controlled tests. No live pass in the measured history.** The wallet's ability to buy also depends on the exit price, account deposits and network fees. A pass does not predict a profit.

## What the scanner saw

The baseline covers 2,924 funded token reviews across 1,082 scans of 129 distinct Solana mints, 24 December 2026 from 02:13 to 11:18 UTC. It excludes reference-only sizing. Repeated observations of the same token are related. This is a diagnostic replay of saved decisions, not a backtest of investment returns.

| Check | Reviews | Interpretation |
| --- | ---: | --- |
| Sized to the wallet | 2,924 | Size Calc approved capacity in all of these reviews. |
| Rug Filter approved | 1,367 | A veto always stops a purchase. |
| Smart Money and Volume Flow both approved | 31 | Each looked for different evidence of demand. |
| Complete buy and return quotes | 78 | A complete quote can still exceed cost limits. |
| Both risk checks passed | 14 | These observations came from three different mints. |
| Best score, 8/12 | 6 | Missing X, Telegram and Dev Check every time. Five also lacked Smart Money, one lacked Volume Flow. |
| Approval or purchase | 0 | There is no measured profit from this sample. |

These counts overlap. Of 420 quote investigations, 188 encountered an unsupported bridge or intermediate asset, 20 missed the audited pool, and 134 stopped at the entry impact limit. Of the remaining 78, 63 exceeded the impact limit and one failed costs. A public comparison found zero acceptable round trips among four examples using the same narrow exchange filter in both directions. A separate pilot favored Raydium v4 when buying through SOL and Raydium CLMM on the way back. Two of five attempts met the indicative quote limits on this later sample. The prices, times and sample mix differed. These checks have no paired historical votes or verified wallet cost and cannot demonstrate a trading advantage.

## How the four checks work

**X Sentiment** looks for original public posts naming the exact Solana mint. [GMGN's X tracker](https://docs.gmgn.ai/index/x-tracker) is an example of matching social activity to a contract address. In Pip, [Weir's time filters](https://docs.weirapp.io/reference/x/searchX) bound the ten-minute sample, and [an explicit final cursor](https://docs.weirapp.io/pagination) is mandatory. Reposts, quotes, replies, duplicate language and incomplete samples cannot manufacture agreement.

These counts describe an earlier scanner. The [current checks](SIGNAL_REVIEW.md) can also research a deep SOL pool with developing buy flow. At a cap of 50 free credits, deciding searches take priority. An eligible early eight can use up to 30. After a very small confirmed first search, there may still be room for another. A new X YES taking a setup to nine can earn one new review of the same pool. [Free data settings](FREE_SOCIAL.md#weir) explain the limits and cooldowns.

**TG Scanner** accepts voluntary contributions to the dedicated bot. [Trojan](https://docs.trojanonsolana.com/telegram-bot-user-guide/watchlist) and [GMGN](https://docs.gmgn.ai/index/gmgn-tg-sniper-bot-sol) illustrate how Telegram can also work as a watchlist and command interface. A bot with a watchlist has no automatic evidence of independent public interest. [Telegram membership counts](https://core.telegram.org/bots/api#getchatmembercount) cannot identify original contributions. See [Telegram's developer terms](https://telegram.org/tos/bot-developers#4-3-data-scraping).

Open **Connect Social.cmd → 9** privately for the participation and withdrawal instructions. Direct submissions can work without group access. No one needs to send funds. The dashboard shows tracking time and the two five-minute account counts before the copy filter. A quiet, still two-sided market can finish an existing window for up to ten minutes. A different pool, venue or quote asset cannot inherit the sample. There were zero qualifying Telegram votes in the baseline. Without ten qualifying independent contributors plus the baseline, growth and spam checks, this remains NO.

**Dev Check** preserves reported sales and rug warnings and requires verified prior history. [Pump's fee-sharing program](https://github.com/pump-fun/pump-public-docs/blob/main/docs/instructions/CREATOR_FEE_SHARING.md) can replace the creator field with a mint-specific [program address](https://solana.com/docs/core/pda). That address cannot provide an external launch signature. It matched 637 reviews, including 13 of the 14 that cleared both vetoes. Another 861 reviews had other non-signing addresses. Pip now reports the limitation, skips impossible signature lookups and resumes interrupted checks of eligible creators with spare capacity. It never promotes an alternate wallet based solely on a name, fee entitlement or provider label.

**Sniper** checks both buying and selling. [BONKbot](https://docs.bonkbot.io/bonkbot/settings/slippage-config) separates buy and sell settings. Pip checks a new [Jupiter quote](https://developers.jup.ag/docs/api-reference/swap/order) for the minimum purchased amount in the reverse direction. If a rejected Raydium CLMM detour balances exactly and its candidate hop uses the audited PumpSwap pool, Pip can spend the single spare quote request on a simpler route. The rejected detour can never be used. A malformed reply, a missed pool or excessive impact cannot earn that retry. Each leg still needs impact at or below 1%. For a verified migration and a qualifying deep SOL pool at the upper ticket, the idle funded scanner tries the direction-specific filters first. Only one fresh retry is available across the batch. Final wallet checks use independent quotes and may disagree.

A scheduling hint uses [Pump's published fee bands](https://pump.fun/docs/fees). The reference screen used $60.41 per SOL, at least $100,000 of depth and a canonical SOL pool at a market cap of at least 29,470 SOL. It identified 364 of the 2,924 reviews, including all 14 that cleared both vetoes. That overlap is historical, with repeated tokens and a single assumed conversion rate. Actual pool fees and execution prices can differ. Fresh two-way prices and independent wallet checks are always required. The scanner keeps room for exploration.

## What the fictional $8.27 balance tests

| Hypothetical evidence | Outcome in offline tests |
| --- | --- |
| Nine other YES votes plus X, Telegram and Dev Check NO | 10/12 can pass, including the unsigned wallet simulation. |
| X and Telegram NO and the other ten YES | 10/12 can pass. |
| X, Telegram and Dev Check all NO | At most 9/12. |
| Eleven YES and one veto | Blocked. |
| Ten YES, two new accounts and a $0.62 buy | Blocked by the immediate stop-loss cost check in the example. |

At the observed [Solana account deposit](https://solana.com/docs/rpc/http/getminimumbalanceforrentexemption) amounts of 754,475 and 767,350 lamports, two deposits tie up roughly $0.092 at $60.41 per SOL. Pip budgets them conservatively. The account reserve may be refundable on closure. It is not a realized loss. At a $0.82 total cap and the maximum entry fee, roughly $0.725 remains for the actual purchase in that example. An exit minimum can still be too low. Direct USDC routes may need only one new account.

The $8.27 end-to-end test uses an invented book, mock prices, mock network replies and unsigned simulation at $59.66 per SOL. The separate cost sensitivity calculation uses $60.41. Neither test moved money. A 15% stop is a trigger. Liquidity, outages or a failed sale can result in larger losses. The no-pause wallet profile can lose its entire balance.

## Follow-up on repeated developer warnings

A change in trading volume cannot clear a previous launch's sale or rug flag. If Dev Check and Rug Filter both voted NO with a prior-launch flag and a fresh audit, a different eligible pool can take that review slot for up to 120 seconds from the audit. The rule applies to completed wallet-sized rejections below seven votes. The same pool must have the same venue and quote token. A changed issuer, a newer contract audit or the expiry of the original audit removes this delay. A report specific to the current launch does not activate it. The scanner keeps at least one review and protects the reserved creator recheck. No vote or market data is reused to trade.

A chronological replay covered 3,196 wallet-sized reviews in cycles 560 through 1,830. On the assumption that each delayed review had a replacement, the new warning rule could delay 154 reviews. The previous rules already flagged four of those for delay. All 154 repeated the warning and scored two or three votes. These are possible opportunities to inspect a different pool. The replay cannot tell whether an alternative existed or would have passed. See [the review tests](../tests/test_adverse_rotation.py).

## Checks for maintainers

Run `python -B -m unittest discover -q` from the project directory with the project environment active. The tests cover the empty social case, the X follow-up, the two branches of the rejected quote, the fee-account check, lost receipts, the two vetoes, Telegram consent withdrawal, and the unsigned wallet cost boundary. See [route tests](../tests/test_bridge_hint.py), [wallet-sized tests](../tests/test_small_wallet_routes.py), [X tests](../tests/test_weir.py), [creator tests](../tests/test_creator_stalled.py) and [Telegram tests](../tests/test_direct_window.py). Never use fabricated posts or test funds in a real session.
