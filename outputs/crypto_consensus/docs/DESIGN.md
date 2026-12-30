# How Pip makes decisions

[Back to the quick start](../README.md) · [Operating guide](OPERATIONS.md) · [Verification](VERIFICATION.md)

## One bot with twelve separate voters

`main.py` starts a guardian that hosts the local dashboard and watches the nonvoting supervisor. The supervisor starts a scan coordinator. That coordinator runs twelve long-lived Python children, one per named rule set. Feed requests and per-candidate votes run concurrently. All voters evaluate the same immutable candidate and account snapshot. Their evidence can be correlated.

Every vote has four fields. For example, a missing contract report can produce the following response.

```json
{"agent":"RUG_GUARD","vote":"NO","confidence":0,"reason":"missing/stale audit"}
```

Each voter counts once. Confidence is a rule-specific indicator from 0 through 100. It carries no voting weight and does not predict a win probability.

The FLIP12 tutorial uses a supplied snapshot and a paper example. Pip applies its own rules to the data available for each token. All three groups vote on the same review.

| Group | Role and process | What earns a YES |
| --- | --- | --- |
| Research | Smart Money · `WHALE_TRACKER` | At least three net buyers from the watchlist or wallets with a swap of $250 or more. Net buying totals at least $750. No wallet contributes over half of positive net flow. |
| Research | Dev Check · `DEV_WATCHER` | Mint and freeze powers are disabled and verified earlier launches show no rug or sale flags. A first-time issuer lacks the required history. |
| Research | Rug Filter · `RUG_GUARD` | **Veto.** Verified contract, mint and freeze controls off, single holder at most 10%, top ten at most 40%, at least 99% LP locked, $25,000 depth, ten minutes of age, a recent independent sale and no observed creator rug or dump flag. |
| Research | X Sentiment · `X_SENTIMENT` | Fresh posts with the exact mint, at least ten independent current authors, at least 25% growth in distinct authors and at most 25% suspected repetition. |
| Scanning | Volume Flow · `VOLUME_ANALYST` | At least 1.5 times the median of three or more earlier five-minute windows, ten wallets and 20 trades. Buys represent 52–85% by count and 52–90% by value. Same-wallet offsets account for at most 25%. |
| Scanning | Liq Hunter · `LIQUIDITY_WARDEN` | Verified depth and lock, both quotes for this pool and size, estimated slippage and impact each at most 1%. |
| Scanning | TG Scanner · `TG_SCANNER` | Same activity thresholds as X, applied to Telegram alone. Excludes forwards and matching X text when available. |
| Scanning | Migration · `MIGRATION` | A completed bonding curve and an active canonical PumpSwap pool for the same mint and quote asset, verified on finalized Solana state within 90 seconds. |
| Execution | Size Calc · `POSITION_SIZER` | The 5%, 7.5% or 10% screening target fits available cash, current equity and position limits. The signer separately checks total cost. |
| Execution | Sniper · `SNIPER_EXEC` | A current two-way quote, costs within limits and an entry trigger using three to six closes, recent support, average price and positive momentum up to 25%. |
| Execution | Exit Manager · `EXIT_MANAGER` | A complete return quote and a modeled round-trip loss of at most 5% before rent. The active wallet session manages actual stops and profit tiers. |
| Execution | Risk Gate · `MACRO_CHIEF` | **Veto.** Fresh BTC and SOL data, BTC above −6%, SOL above −10%, 24-hour range below 20%, account within limits and a viable exit. A confirmed migration problem or expired positive proof blocks entry. |

Discovery starts with fresh prices in supported pools. The lead slot favors a measured surge of at least 1.5 times the median of three or more separate five-minute intervals. Its initial screen requires at least 20 trades, 52–85% buys by count and a five-minute price change between 0% and 25%. A compatible rising pool can receive a research slot while history builds. The hourly turnover and pool age screen remains a tie-breaker. A separate slot can resume an unfinished issuer review. Recent rejections rotate behind other fresh opportunities. All 12 voters still require their own evidence.

Discovery keeps up to 90 active pools on a 25-minute watchlist. A rotating batch of up to 30 gets a fresh price when those pools disappear from normal discovery. A changed pool, venue or quote currency invalidates a watchlist match. The scanner also checks [Raydium’s public pool directory](https://docs.raydium.io/api-reference/api-v3/overview) for direct USDC pairs every five minutes. One extra DEX Screener batch can verify up to 30 of these. The exact pool must be the deepest matching pool returned for that mint, with at least $25,000 in liquidity. A direct pair may reduce account costs. It still needs an executable route, current wallet checks and the same ten approvals. A Raydium pool has no verified PumpSwap migration.

Size Calc, Sniper and Exit Manager return NO without an eligible wallet. Watch mode still calculates a budget target, analyzes recent closes and reports the full exit check using conservative fee estimates. The dashboard’s seven-of-nine market screen counts the first eight roles and Risk Gate, including both vetoes. It never approves a purchase or queues one for later.

### Which pools get reviewed

With a funded, authorized and idle wallet, Pip can also request [Jupiter’s five-minute top-traded list](https://developers.jup.ag/docs/api-reference/tokens/category) once every five minutes. The request carries no wallet address, account data or API key and yields to the shared quote queue and rate limits. A prior approval, pending trade, open position, stale account or halt disables this extra search. Quote and exit checks have priority.

Pip keeps only mint identifiers from this list. It independently checks up to 30 additional mints against current DEX Screener prices. Only the deepest returned pool qualifies, and it must match a canonical PumpSwap address. The pool must be at least ten minutes old and show at least $25,000 of liquidity, $1,000 in five-minute volume and 20 trades including both buys and sells. These tests identify leads. A full Migration vote still requires a fresh on-chain check.

The **Pool search** panel counts active pools on supported venues before ranking. It shows the subset quoted directly in USDC, plus how many rejected candidates were deferred. A price label cannot prove a route. For otherwise comparable activity and chart readiness, a direct USDC pool gets priority, followed by a pool deep enough to reach the top sizing tier. An issuer retry and a rotating research slot remain available. The extra USDC routing hint excludes unnecessary bridge venues. Both quotes must still match the audited pool.

Two failed reviews with a weak chart and enough independent shortfalls to rule out ten votes can release a review slot. For a repeated issuer warning or history limit the delay lasts up to 150 seconds. For a repeated unsupported path or excessive entry impact it lasts up to 55 seconds. A material market change or recovered entry can end the delay early. When two distinct snapshots also show the same creator issue and five-minute changes outside the allowed range, a large price move that stays outside the range can defer a repeat for up to 90 seconds. A return to the allowed range ends this extra delay. Only repeat scheduling changes. No old ballot, approval or price becomes current. If no alternative exists the scanner can revisit a rejected token.

**Flow search** reuses the existing public trend panel. It filters out already scheduled mints before selecting up to 30 additions. Existing free quote slots come first, with at most one extra DEX batch on eligible funded scans. Up to 12 watch slots can collect a history for quieter candidates. A warm-up observation is never an approval. Fresh measurements of turnover and buy counts can bring a recovering pool back sooner. An identical timestamp cannot count twice toward a repeat hold. Promising volume windows get an earlier turn at the limited transaction feed. The token, pool, wallet evidence, prices, timing and gates are always checked again.

### Public trade samples

The continuous scanner shares a rolling seven-call budget across new pools, trending pools and trade samples on [GeckoTerminal](https://api.geckoterminal.com/docs/index.html). One listing can use a slot per minute, with trending first when due. Other listings wait. The existing queue can still revisit older launches. Individual trade requests start at least 350 milliseconds apart and wait at most two seconds for a slot. Failed calls count. A rate-limit response pauses all GeckoTerminal reads on the scanner until the provider’s retry time. After a rate limit the same scanner reduces the rolling limit to four calls per 60.05 seconds and two per 20 seconds. New listings can use at most one slot every three minutes. A partial response, conflicting fill or malformed feed cannot become affirmative proof via an outage fallback.

On a rate limit or a full local request window, eligible PumpSwap markets quoted in wrapped SOL can start listening through the existing [Shrine](https://shrine.trade/pump/data-api/overview/) backup while their contract audit runs. The scanner still waits for the audit before using a sample. It can switch subscriptions during an outstanding read on the same connection. Old subscriptions are removed first, and old samples cannot follow a removed or changed pool into a new review. There is still one connection and a maximum of seven subscriptions. The fallback data wait is capped at 2.7 seconds.

The dashboard's **Trade samples** row separates recent independent sales, limits on primary requests and receipt of backup data. Those counts can overlap. A backup sample can be too sparse to verify a sale. A successful empty result from the primary source stays empty. There is no merging of partial samples.

### Counting the ballot

In the dashboard, **Reach 10?** compares up to 80 recent complete live ballots where Size Calc approved the size. Opening a candidate shows how many more approvals were needed and the effect of missing social evidence alone. A measured NO stays a NO in that comparison. These figures never change the recorded decision or override a veto.

With Telegram channel sizes alone, TG Scanner cannot approve activity. If X also lacks original posts, all ten remaining voters must agree. If Dev Check is also missing, the ceiling is nine. X can supply the tenth vote only when a genuine sample qualifies. The wallet still independently checks the latest route, account costs and exit feasibility.

`core/voting_engine.py` validates identities, types and the exact response schema. At least ten YES votes and both mandatory YES votes are required. A missing, malformed, duplicate or failed vote blocks the whole decision. A risk veto immediately makes an entry ineligible. Pip still records the remaining responses for inspection. The supervisor has no vote.

Indicators remain heuristics, even if all twelve voters agree. Unobserved ownership, manipulation and liquidity changes remain possible.

### Supervision

The voters provide their own process IDs and heartbeats. The parent rejects a stale heartbeat or a repeated PID. A replacement voter has to return a new ballot. An individual vote times out in 1.5 seconds. An eight-second silence triggers recovery. The outer supervisor checks the coordinator every two seconds, tracks slow or failed scans and restarts an unhealthy process with backoff. Failed market requests remain visible as data gaps.

The wallet has a separate local authorization window. A guardian, supervisor or scanner generation change invalidates consent. Voter replacement also requests a stop. A stopped signer needs a new local approval. The web dashboard, models, MCP and configuration files have no wallet authority. See [Uptime](UPTIME.md).

## Evidence

Within the same activity tier, a chart meeting the entry criteria comes first. A rotating watch retains observed prices only while the mint, pair, venue and quote currency match and consecutive timestamps are at most 100 seconds apart. A missed check adds no bar. Sniper evaluates the current chart again after trade history arrives.

- [DEX Screener](https://docs.dexscreener.com/api/reference) supplies profiles, boosts, pool prices, age, turnover and liquidity. A paid boost is only a discovery lead. Only the deepest matching Solana base-token pool is retained per mint at observation time.
- GeckoTerminal supplies [new pools](https://docs.coingecko.com/reference/latest-pools-network) and [trending pools](https://docs.coingecko.com/reference/trending-pools-network). A bounded queue revisits young launches between 10 and 30 minutes of age. DEX Screener reprices up to 20 trending tokens and 30 revisits. Trending identifiers may be reused for up to five minutes. Discovery never contributes a YES by itself.
- Free Binance Web3 rankings add up to 30 Solana leads per refresh. Migration listings, developer counts, social rankings and links are context only. Every lead still needs a fresh DEX price and its own evidence. No Binance account is connected by these requests.
- [RugCheck](https://api.rugcheck.xyz/swagger/doc.json) supplies controls, risk flags, holder accounts and market lock evidence. LP evidence must match the exact pool. Wallet grouping and LP exclusions are conservative. A configured [Solana RPC](https://solana.com/docs/rpc/http/getaccountinfo) adds an independent cross-check. Reports cannot identify every related owner or malicious project.
- GeckoTerminal’s [pool trades](https://docs.coingecko.com/reference/pool-trades-contract-address) provide a limited recent sample. [Shrine](https://shrine.trade/pump/data-api/overview/) can supply recent PumpSwap trades against wrapped SOL during a GeckoTerminal outage. Pip uses one sample per review. One signer may represent several wallets or an intermediary. Large swaps do not prove skill, and offsetting flows do not prove manipulation.
- [Kraken](https://docs.kraken.com/api-reference/market-data/get-ohlc-data) and [Coinbase](https://docs.cdp.coinbase.com/api-reference/exchange-api/rest-api/products/get-product-candles) supply USD candles. Binance USDC fallback uses USDC/USDT bars and a recent [CoinGecko](https://docs.coingecko.com/reference/simple-price) USDC/USD check. Fallback charts cannot authorize new trades. Wallet settlement marks require Kraken SOL/USD and USDC/USD inside configured bounds.
- The supervised scanner validates finalized mint bytes with [getMultipleAccounts](https://solana.com/docs/rpc/http/getmultipleaccounts). Verification failure, a mint-program conflict, unsupported venue or unsupported quote asset triggers the contract veto. Migration checks the curve, pool authority, mint pair, vaults, reserves and trading flags together. Other venues receive no migration approval.
- [GMGN](GMGN.md) can identify prior launches and adverse sales. The [evidence guide](EVIDENCE.md) explains developer verification, volume history and separate X and Telegram samples. Watchlists and optional Grok review are described in [Operations](OPERATIONS.md).

### Before the vote

Pip quotes the screening amount in USDC, then checks selling the entire minimum token output through the same audited pool. It keeps the wallet address private during screening. Both quotes must be at most 60 seconds old and come from one check lasting at most 12 seconds. A change of size, mint or pool invalidates the pair.

**Which Jupiter endpoint is used?** [Order](https://developers.jup.ag/docs/api-reference/swap/order) works without an account. It accepts exchange exclusions, so it can still return a route through a venue or an extra asset that the wallet cannot validate. It remains available for direct USDC, watch-only and other conventional reviews.

For verified SOL-paired PumpSwap markets in an idle, funded, authorized session, the scanner uses [Build](https://developers.jup.ag/docs/api-reference/swap/build). It requests the wallet’s four allowed venue labels, 36 route accounts at most, exact input, fixed routing, a v0 instruction layout and 75 basis points of slippage. A fresh random public point stands in for a trader for just one pair of requests. No secret key is generated. The scanner never uses the wallet's address. It decodes and discards the unsigned instructions. No preview instruction, public point or lookup table is forwarded for execution.

Before a preview can count, both legs must meet the scanner’s one-pool policy and the wallet decoder’s instruction and account checks. The only intermediate asset allowed is wrapped SOL, via Raydium v4, CLMM or CP. The candidate hop must be on the audited PumpSwap pool. Stale migration proof, a wrong token, a price failure or a malformed response clears both legs. No second endpoint is tried after a preview refusal. Both readers share a paced queue and cooldowns. The wallet later obtains fresh independent instructions for the actual size, checks market prices, validates final costs and simulates the balance changes.

The scanner overlaps trade history with contract research, checks the migration alongside any secondary audit, and completes audience lookups before pricing. It sends promising pools to the rate-limited quote reader first and restores discovery order before voting. If a validated purchase already exceeds the 1% impact limit, the reader skips the exit request and clears both quote legs. The exact 1% boundary still needs a return quote. **Sniper** shows chart readiness separately from route coverage. A good chart alone cannot authorize entry.

Risk Gate rejects missing or partial quotes, impact above 1% or a return below 95% after estimated network costs on both legs. The minimum output already includes exchange charges. Account rent is checked separately. These requests cannot sign or send a swap. Separate [Jupiter USD marks](https://developers.jup.ag/docs/price) are informational and stop during wallet authorization.

## From approval to a finalized swap

1. **Revalidation.** `live/admission.py` matches the scanner run, cycle, mint, wallet and evidence fingerprint. It requires twelve distinct healthy workers, recent USD market data and a fresh ballot during the user-authorized session. It recomputes the ballot with the actual portfolio. There can be at most one new entry attempt for the same batch.
2. **Route.** A [Jupiter Swap V2 build](https://developers.jup.ag/docs/swap/build) supplies unsigned instructions. Original SPL assets use a narrow subset of Raydium, Raydium CP, Raydium CLMM and Pump.fun AMM. Wrapped SOL can serve as a bridge. Token-2022 support is limited to plain mints or an immutable, self-bound metadata pair and an unshared PumpSwap V4 candidate leg. Unknown extensions, transfer fees, delegates, hooks, mutable metadata and incompatible account layouts fail closed. Final preflight checks the pool, its vaults, and the program of each asset. See [Solana extensions](https://solana.com/docs/tokens/extensions) and [PumpSwap](https://github.com/pump-fun/pump-public-docs/blob/main/docs/PUMP_SWAP_README.md).
3. **Price.** The fresh entry price must be within 3% of the ballot’s USD price. The route and minimum output are checked separately against spot, with a 0.75% slippage setting. The entry and immediate return quote must use the audited candidate pool. The reverse quote must also satisfy the sell price band at the minimum purchased quantity and recover at least 95% of the input. There is no assurance that it will exist later. Protective sales may use a different allowed route.
4. **Preflight.** `live/routes.py` and `live/preflight.py` check instruction layout, signers, permitted accounts, token controls and address tables. A [Solana transaction simulation](https://solana.com/docs/rpc/http/simulatetransaction) checks expected effects before signing. It never creates a portfolio fill. Maximum fee is 50,000 lamports, rent is limited to 5,000,000 lamports, and at least 0.001 SOL must remain. Buys also reserve three maximum fees per open lot including the planned lot.

   The modeled round trip must retain at least 95% of principal after trading and network costs. A separate return quote must also retain 95% after the buy fee and maximum exit fee. Rent is checked separately. The conservative proceeds after reserving the exit fee must exceed 85% of the total debit including rent. A fixed-profile account must also stay at or above its floor. Pip never assumes [token-account rent](https://solana.com/docs/tokens/basics/close-account) will be recovered. Tiny trades may never meet all requirements.
5. **Submission.** The foreground session checks the decision, wallet, quote ages and stop flags again. It signs locally, records a single pending public signature, checks again and attempts submission once. An interrupted or uncertain attempt blocks new orders. No signed transaction is saved for replay.
6. **Settlement.** Only a [finalized transaction](https://solana.com/docs/rpc/http/gettransaction) matching the expected owner, signature, token deltas, fee and rent can update a position. Recovery uses the original signature. A duplicate receipt does not create a duplicate fill. Cash is recorded in USDC base units and marked to USD. Network costs and account rent affect the strategy’s results.
7. **Exits.** The wallet checks positions on an approximately ten-second loop when healthy. It prioritizes exits over new entries and rotates through blocked routes. A pending transaction, unavailable supervisor, missing fresh price, frozen account, exhausted SOL reserve, incompatible route or stopped wallet can delay or prevent a sale. A protective exit does not require another bullish entry ballot. Unsuccessful attempts on one route do not reset the order of all other exits when a third quote changes. Profit sales preserve a maximum-fee reserve for protective exits on the remaining lots. On a finalized partial sale the verified preflight high is retained for the trailing stop, even across a restart. A fresh independent mark is still required. The offline ledger separately checks the actual partial sale proceeds after the full network fee.

## Small orders

The first balance includes native SOL and USDC. The total cannot exceed $10 at either market value or with USDC counted at $1. At least 0.01 SOL is required. Both choices keep the maximum entry cost at or below 10% of current equity. Fees and account rent count toward that limit.

- **Fixed** requires at least $8.50 at both valuations, a minimum $0.50 purchase and a $1 maximum including costs. Below $8.50, the account pauses for at least 24 hours. A local session choice can allow hard and trailing stops during that pause.
- **Net balance** uses the first confirmed market value. The minimum principal rounds 5% up to cents. The maximum cost rounds 10% down to cents. The account has no daily drawdown pause. The initial confirmation warns that repeated losses can exhaust the balance. The individual exit rules and macro veto still apply.

The profile is set only in a local, interactive wallet session. The second finalized balance must match the raw amounts reviewed. Its slot cannot be older than the preview. After 30 seconds the slot must have advanced. A changed displayed starting value or size limit also cancels a new net-balance authorization. A prior funded book keeps its profile. The private book binds the original principal to the account record. Reopening a session still requires consent. The scanner cannot set a principal or clear a halt.

Pip checks that the minimum purchase fits with the full 0.00505 SOL allowance for two token accounts and a network fee. The voter converts the 50,000-lamport fee ceiling using the verified SOL price and rounds up to $0.0001. With net balance, if the allowance would truncate a larger approved target, Pip requests [rent-exempt minimums](https://solana.com/docs/rpc/http/getminimumbalanceforrentexemption) for both possible new accounts. This public request uses the account sizes alone. For a standard token, both are 165 bytes. A supported Token-2022 account uses 170 bytes alongside the 165-byte wrapped SOL account.

Pip reserves both costs plus the fee ceiling within the original spending limit. The approved target and 10% of current equity remain binding. It ties the estimate to one scanner run, cycle, mint and token program for at most 30 seconds. The unsigned simulation independently checks the actual account creations, fees and resulting balances. An actual rent charge above the estimate, an expired quote, inconsistent costs or insufficient room for the protective sale blocks the purchase. No later adjustment can increase the planned purchase.

The [benchmark](BENCHMARK.md) translates the exit rules into risk units. It has no path to order submission.

The controller can enforce a spending policy only while the code, local computer, operating system and providers are trustworthy. The $10 limit lives in this software. Anyone holding the signing key could bypass it. Public chains expose transactions. Market providers may learn query terms, IP addresses, requested tokens and, when necessary for a quote, the public wallet address.
