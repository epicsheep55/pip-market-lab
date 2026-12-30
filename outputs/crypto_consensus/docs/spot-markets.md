# Pip Markets and category teams

Open **Open Pip.cmd**. On the usual port the [Markets](http://127.0.0.1:8765/), [Teams](http://127.0.0.1:8765/#teams) and [Signals](http://127.0.0.1:8765/#signals) screens use only public spot data. The [Solana wallet and launch dashboard](http://127.0.0.1:8765/wallet) retains its own workers, evidence checks, history and private authorization. Older links to #agents, #checks, #overview and #history open that dashboard.

## What the prices mean

The front page starts with BTC, ETH, SOL, BNB and XRP when available. The popular list then ranks other classified assets by reported 24-hour turnover. It leaves out the teams for memes and launches, unclassified listings and reference assets. Choose **All tracked** or search by ticker for the broader list. The feed can include listings outside your region or tokenized financial assets. Tickers alone do not verify identity.

The green or red percentage looks back over 24 hours. It cannot predict the next day. The initial range bar locates the last price between the day's low and high. A trace replaces the bar after at least three local observations. It covers at most 40 minutes. A visible 10 YES with two pending checks cannot produce a signal.

Market data comes from the [Binance public market-data service](https://github.com/binance/binance-spot-api-docs/blob/master/faqs/market_data_only.md). The [exchange catalog and tickers](https://github.com/binance/binance-spot-api-docs/blob/master/rest-api.md) supply publicly listed USDT and USDC spot markets. The reader caches metadata for an hour and checks rolling prices approximately every 65 seconds after a successful read. It uses no key, cookies from the user's browser or account endpoint. One request covers all teams. The displayed asset uses the more heavily traded eligible pair by quote turnover. USDT and USDC units are compared at parity for sorting and the illustrative order-size screen, without converting money. Stale quotes, halted markets and inconsistent prices are omitted. Service limits and temporary outages can reduce coverage.

## Reading a team report

| Team | Focus |
|---|---|
| Major coins | BTC, ETH, SOL, BNB, XRP |
| Blockchain networks | Network tokens including ADA and AVAX |
| Scaling | Rollups and other capacity projects |
| DeFi | Trading, lending and staking protocols |
| AI and compute | AI services and distributed computing |
| Infrastructure | Oracles, storage, messaging and developer infrastructure |
| Gaming | Games, virtual worlds and gaming networks |
| Payments | Payment tokens and payment networks |
| Memes and launches | Named memes and launch platforms including PUMP |
| Other assets | Unclassified listings, including possible memes or tokenized shares, with price tracking only |
| Fiat and reserves | Reference assets, including wrapped and staked tokens, with price tracking only |

These are editorial groupings specific to the public symbols. See the [additional references](spot-symbols.md). Lists change. A name in this table does not identify a contract on another network.

During each update, the dashboard assigns an independent review to each team on a pool of at most four CPU threads. Evaluations for each coin use twelve deterministic checks in sequence. Nine teams vote using distinct constraints in agents/spot_panel.py. Reference and unclassified assets receive prices only. The Time Machine experiments run separately. No language model, agent credit or paid provider runs per coin.

Market risk and liquidity are mandatory. The panel compares the matching BTC quote currency, daily range, spread, activity, available quantities, volume-weighted price and recent momentum. A flag needs at least ten YES votes, both risk approvals and no pending checks. Two short windows require actual price history in exactly the same pair. A data gap longer than 150 seconds resets the window. Invalid data can prevent a flag. The confidence field grades reading quality. Scores do not give probabilities of profit.

## What happens after a flag

The team chooses from qualifying assets by vote count, then turnover and symbol. It records at most one comparison every 20 minutes. A team may have multiple qualifying markets while it is following an earlier one. The Signals screen follows the starting ask and the first bid observed 15 to 18 minutes later in the same pair. A missing observation remains missing. The change shown is the later bid times 0.998, divided by the initial ask, minus one. The 0.20% allowance is illustrative. It is independent of any actual account's commissions. A second comparison uses the corresponding BTC pair with the same allowance and matching times within 30 seconds. A positive difference against BTC can still mean a loss. For BTC itself the comparison is redundant.

The quote comparison omits fill availability, account eligibility and exact fees. The [published minimum](https://github.com/binance/binance-spot-api-docs/blob/master/filters.md) shown when available is one constraint. Other filters can apply even when the amount clears that minimum. The $0.82 example comes from a fictional sizing exercise. It is never sent to the exchange and cannot change a real wallet's policy. A signal on a market with a higher minimum is counted as a price observation only. The app does not combine signals into a portfolio return.

## Privacy, storage and interruptions

The dashboard offers read-only market data on a loopback port. The browser cannot trigger upstream requests or submit orders. The spot reader has no wallet connection and its output never enters the signing process. These extra teams do not expand the asset types accepted by the Solana execution strategy.

Only bounded public observations for the last day may be saved in runtime/spot-research/signals-v1.json. The price windows start fresh on restart. A missing or damaged log suppresses restoration, and a changed or invalid history is left untouched. The guardian runs the monitor while Pip is open. Stopping Pip or shutting down the computer interrupts collection. No Windows service or scheduled job is installed.

Keep signing credentials private. Real trading can lose the entire balance. A prior approval, an attractive historical return or successful software tests do not establish a profitable strategy.
