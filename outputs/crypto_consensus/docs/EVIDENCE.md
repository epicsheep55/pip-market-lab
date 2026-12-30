# How to read the evidence

[The twelve roles](DESIGN.md) · [Private social setup](FREE_SOCIAL.md) · [Operating guide](OPERATIONS.md)

**12/12 online** counts responsive workers. **10/12 YES** counts approvals for one token. Each token has six evidence checks. For a scan of three tokens, **11 of 18 checks** means Pip had complete data for eleven of the eighteen checks. This number measures coverage separately from the twelve voting processes. A source showing **2/3 complete** covered two of the three reviews. A complete sample can still produce a NO. A connected account, a public link or a channel size cannot establish that anyone discussed this mint.

On [Checks](http://127.0.0.1:8765/#checks), the green voter count is separate from the token count. Choose a row to see why each token counted or was skipped. **On hold** can mean that the one token chosen for X is waiting for free searches to resume. **Social connections** lists the allowance and earliest next search in UTC when known. Open a token to inspect X, Telegram, Creator, Migration, Volume and Entry/exit at review time. With both social feeds missing, all ten other roles must vote YES. A third NO or either veto blocks the purchase. Only the local wallet session can submit a swap.

## Public data

Dev Check reads finalized creator activity in Solana's [legacy, v0 and v1 transaction formats](https://solana.com/developers/docs/rpc/http/gettransaction). A v1 response must match the [documented message structure](https://solana.com/developers/docs/rpc/json-structures). Unknown formats and ambiguous changes remain unverified. These reads do not expand the formats the wallet may sign.

- **Discovery.** [Binance Web3](https://github.com/binance/binance-skills-hub/blob/main/skills/binance-web3/meme-rush/references/cli.md) supplies public Solana launch, trading and social rankings. Pip also checks Pump.fun migrations paired with native USDC every six minutes. Up to three of those and three candidates with broad recent buy activity can use duplicate or recently idle slots in the same 30-mint discovery allowance. These are search leads only. They use no Binance account. Pip reprices each candidate through [DEX Screener](https://docs.dexscreener.com/api/reference) and keeps its deepest quoted pool.
- **Trade activity.** [GeckoTerminal](https://docs.coingecko.com/reference/pool-trades-contract-address) supplies recent swaps. For outages or rate limits, [Shrine](https://shrine.trade/pump/data-api/overview/) can stream up to three PumpSwap pools against wrapped SOL. It needs matching pool prices and contemporaneous SOL/USD rates. Set `PIP_SHRINE_ENABLED=0` to disable it. Pip never merges providers to turn a sparse sample into a pass. The backup waits up to the existing 2.7 seconds for ten different wallets. The wait depends only on participation. It returns the available sample at the deadline even if many fills came from one wallet. Repeated messages cannot displace distinct transactions, and conflicting signatures are excluded.
- **Volume.** Five or more distinct recent transactions support wallet flow estimates. The newest qualifying swap must be within 120 seconds. Rug Filter also requires a recent standalone sale by a wallet other than the creator. Volume Flow compares five-minute turnover with the median of 3–11 earlier nonoverlapping windows from the same mint and pool within an hour. A cold start takes at least 15 minutes. The live scanner can resume from recent raw DEX totals in `runtime/mainnet/dex-volume-v1.json`. On the first upgrade it also checks recent, intact market records. Missing, contradictory, stale or mismatched intervals cannot count. The checksum detects corruption. Anyone who can edit the scanner files is outside this safeguard. No price, sale, vote, trade or wallet is restored by the volume cache.

The funded scanner checks [Jupiter five-minute listings](https://developers.jup.ag/docs/tokens/token-information) for participation and buying by dollar value as well as trade count. It keeps only the mint for independent pricing. A quiet canonical PumpSwap pool with a direct USDC pair or a plausible lower-fee SOL route can use spare capacity in the existing twelve baseline watches. The watch cannot vote and expires after 25 minutes without independent rediscovery. The pool must show fresh activity again to enter a review.

A measured surge with at least $3,000 in five-minute volume gets a preference among otherwise comparable funded candidates. Smaller surges stay eligible. The wallet sample must independently show at least three qualifying net buyers, at least $750 of combined net buying and no buyer over half of positive accumulation. Volume Flow needs ten distinct trading wallets, at least twenty trades, a buy share of 52–85% by count and 52–90% by sampled dollars, at most 25% same-wallet churn and at least 1.5 times prior median volume. Same-wallet churn is a proxy. A sample cannot establish who controls every wallet.

**Recent reviews** shows how often Smart Money and Volume Flow both voted YES on the same review and how many of those also cleared both risk checks. A review can repeat the same mint. No combination of these four checks alone authorizes a trade.
- **Migration.** Pip checks the completed [Pump bonding curve and canonical PumpSwap pool](https://github.com/pump-fun/pump-public-docs/tree/main/idl) in one finalized Solana snapshot, including both reserves and whether trading is enabled. The timestamp dates the check. It cannot establish the historical migration time. Unsupported pools vote NO. A confirmed mismatch, pause or expired affirmative check also triggers Risk Gate.
- **Entry and exit.** On a verified SOL-paired PumpSwap market, an authorized idle wallet allows a [constrained route preview](DESIGN.md#before-the-vote) that never sends the wallet address. The scanner requests fresh buy and sell paths with the same limits as the signer. The [Jupiter order reader](https://developers.jup.ag/docs/api-reference/swap/order) remains available for direct USDC and other markets. Only that reader can spend one extra shared request to replace a structurally valid but unsupported bridge. It never retries a price or cost failure. Extra assets and unverified routes cannot count as usable quotes.
- **Costs.** A direct USDC pool may need fewer accounts. A deep canonical SOL pool may fall into a lower [Pump fee tier](https://pump.fun/docs/fees). Those observations help choose which market to inspect. They never set a price, replace a veto or grant a vote. If every slot has a qualifying surge, an unrelated delayed review cannot promote a quiet alternative over it. The dispatcher preserves issuer follow-ups and a rotating slot. The wallet can reject even a complete route when fees, account costs, liquidity or the new market price make the order unsafe.

## Dev Check

Pip reads [RugCheck](https://api.rugcheck.xyz/swagger/index.html) and keeps up to 4,096 observed launches for 90 days in `runtime/evidence/launches.sqlite3`. This index stores public mints, creators, timestamps and risk flags. Earlier launches can also come from provider lists, [GMGN](GMGN.md) or public [finalized Solana transactions](https://solana.com/docs/rpc/http/gettransaction). A private `CREATOR_RPC_URL` is optional and may consume paid quota. Never enter a wallet key there.

A YES requires all of the following.

1. The current mint and creator match the report. Mint and freeze powers are disabled. No unresolved ownership or abandonment warning remains.
2. One to three earlier launches match the creator's signed mint creations and prior holdings. Each has a matching report and positive liquidity, volume, buys and sells on the same market within the past day.
3. The review is fresh within 120 seconds, with no unexplained outflows or rug or sale warnings. Observed creator sales of $250 or more in five minutes count as a warning, even across split sales. A confirmed adverse flag reaches Rug Filter.

A **Risk flag** records a confirmed adverse finding. A timeout in the rest of that investigation cannot cancel the warning. A current-mint sale warning lasts through the remainder of its five-minute observation window. Earlier mint warnings remain distinct. A transfer alone does not establish a sale. The scanner continues checking earlier launches for confirmed warnings even after it sees an unexplained outflow.

On an idle, authorized scanner using the default public endpoint, Pip reads [finalized signature records](https://solana.com/docs/rpc/http/getsignaturesforaddress) in pages of up to 1,000. It continues from the last signature of the previous page, including a failed transaction. A full page requires another request, even at the 12,000-record work limit. Going over that limit, failing to reach the end, missing older records or finding conflicting finalized data prevents clearance. One-shot and custom RPC checks retain their original single-page limit of 999 records and 240 successful transactions. They never make additional paid requests to continue a page.

Each success needs a [parsed finalized transaction](https://solana.com/docs/rpc/http/gettransaction). Failed entries still count toward the record limit. Launches must match the same creator and mint. A first launch, ambiguous outflow, identity conflict, missing previous market or incomplete report leaves Dev Check unverified. More than three prior launches cannot qualify. Pip still checks up to three earlier RugCheck reports for warnings.

Pip can retain parsed facts about immutable transactions in memory for two hours, or up to 24 hours for histories over 600 successful transactions. The list itself must be fresh within 90 seconds of the first page. No continuation restarts that clock. The scanner retains fingerprints of interrupted lists to reject missing or altered records. No partial list, expired page or cached refusal can supply a YES. A restart discards this in-memory progress.

When several issuers are ready, Dev Check starts with the fewest remaining transactions. Concurrent reviews of the same issuer share matching reads. A foreground review checks up to six new transactions during discovery or three during corroboration. If more than six remain, the default public reader can use spare capacity for one matching pool per scan, up to six details while reserving four calls for other work. This task cannot cast a vote or grant clearance. The scanner shares a limit of 18 RPC calls and nine extra report or DEX calls per minute across creator jobs. Larger histories may take many scans or remain incomplete. Completed ballots stay unchanged.

A listed creator can be a [Pump fee-sharing address](https://github.com/pump-fun/pump-public-docs/blob/main/docs/instructions/CREATOR_FEE_SHARING.md). That address cannot sign a launch. For an eligible PumpSwap market, the idle scanner can trace the mint's original transaction and verify the signing creator. A new review of that exact market must verify the launch identity and history before a YES. Both identities remain subject to adverse checks. See [launch evidence and exclusions](SIGNAL_REVIEW.md#dev-check).

A large signature request may take up to 12 seconds of read time. Paging uses the existing request budget, yields to active positions and stops on provider limits. Incomplete lists may resume during two additional background turns. Beyond 240 successful transactions, bulk verification uses spare public requests. The last six or fewer can finish during a regular inspection. Even at six background reads every 30 seconds, 1,000 successes need roughly 83 minutes and 12,000 need nearly 17 hours. Contention and rate limits can make completion impossible before the evidence expires. A complete signature list alone cannot approve a developer.

Public nodes can omit older records. One wallet's history cannot reveal all related wallets or establish that a project is safe.

**Prior liquidity flagged high risk** means that a report on an earlier launch identified a serious liquidity risk. Dev Check withholds its approval. This warning alone does not establish that the creator pulled liquidity or sold tokens.

**Quieter trading periods** can help establish the baseline used to measure a later surge. Pip records a new five-minute total for an already watched market when the pool is unchanged, quotes are fresh, both sides traded and liquidity remains at least $25,000. A quiet follow-up adds no vote, extends no watch and cannot by itself reach the trading queue. A new discovery must still pass the usual screening. See [pool selection](DESIGN.md#which-pools-get-reviewed).

## Social votes

X Sentiment and TG Scanner score each source separately. Each needs two consecutive five-minute windows with at least five matching posts and three distinct authors in each. The newest post must be within 120 seconds. A YES needs at least ten independent current authors, at least 25% growth in distinct authors and at most 25% suspected repetition.

Only exact mint references with usable wording can establish independent accounts. Accounts need not represent different people. In every Telegram mode, repeated wording and forwards cannot create freshness or growth. If a matching X sample exists, copies cannot add authors or reduce the repetition risk. They cannot shrink the prior baseline to make growth look larger. Telegram may pass on its own when X has no sample. The ballot identifies when no X comparison was possible. An X opinion or claim label does not establish truth.

### Optional connections

Open **Connect Social.cmd** privately and follow [the setup guide](FREE_SOCIAL.md). Keeping both services disconnected is allowed. Saved settings take effect on a later scan.

For [verified Telegram group opt-ins](FREE_SOCIAL.md#member-mode-for-public-token-discussions), choose **M**. A moderator must add the dedicated bot as a regular member. **D** adds direct, voluntary submissions for tracked mints to this profile. It permits reading the bot’s private updates and can clear the queue. Pip sends no messages. It discards unrelated content. An enrolled group takes priority for a token and the two samples are never combined. Direct submissions measure participation in this bot, not public group activity. Ten continuous minutes of observation are required. **U** restores group-only mode. **8** stops collection and **9** shows the participation notice. Guest Mode uses option **7** where available.

In group, guest and direct modes, eight non-social votes can qualify for a deciding X search if the Telegram sample qualifies. Comparing the two can uncover copies. The nine-vote route remains available without Telegram. A [limited early search](FREE_SOCIAL.md#weir) can also cover promising eights on the 50-credit setting.

- **Telegram.** Option 1 checks public member counts only. Option 2 adds a dedicated bot for authorized public groups with informed consent. Only explicit `/pipshare@YourBot` submissions contribute. Keep privacy mode on, use no admin rights and allow at least ten minutes of uninterrupted collection. Polling can acknowledge the bot's entire update queue. Never reuse a bot.
- **Weir.** Option 3 connects a dedicated, free-only [Weir](https://weirapp.io) workspace with read access. Option 6 sets a local cap of **0, 25 or 50 free credits per UTC day**. Zero pauses searches. Weir is independent and unlicensed by X. Coverage may be incomplete. Pip rejects paid, mixed or uncertain balances. Keep the workspace unshared with no card, billing or paid credits because the balance can change between checks. Both test and live keys use credits. The local quota journal survives restarts.
- **Search timing.** Remote X searches require a full two-way quote and end their sample 15 seconds before collection. When the wallet is active, Pip runs the local rules to prioritize a candidate with nine qualifying non-social checks, including both risk approvals. If no deciding search is available, qualifying eight-vote setups may receive the bounded early sample described above. Complete results still go through the full twelve-worker ballot. The estimate can never place an order. A temporary balance delay in a funded account saves the X slot. Unfunded research mode may sample a validated quote. Weir waits at least 30 minutes between samples and may wait longer. Missing, truncated or stale results cannot earn a YES. Local exports and the Telegram reader can run independently.

### Authorized rolling files

Choose one source per platform. Keep exports private and refresh each complete file atomically. The maximum file size is 1,000,000 bytes.

| Platform | File | Required settings |
| --- | --- | --- |
| X | `runtime/evidence/x.jsonl` | `ENABLE_X_EXPORT=true` |
| Telegram | `data/telegram.jsonl` | `ENABLE_TELEGRAM_EXPORT=true` and `TELEGRAM_CONSENT_CONFIRMED=true` |

Use one JSON object per line. The first row needs `type` set to `coverage`, integer Unix seconds `from` and `through` spanning at least ten minutes, and an integer `events` matching the remaining rows. Coverage must end within the past 120 seconds. Telegram requires public, consented data with `public` and `consented` both true on the header. Desktop chat exports and private archives are unsupported.

Each event needs a unique string `id`, stable pseudonymous `sender_id`, Unix seconds `posted_at` and `text` containing the full mint. Mark forwards with `forwarded` set to true. Mint-only rows cannot support copy checks. The source operator is responsible for permission and accurate coverage.

## Optional paid X search

Direct X API access is off by default. Check [X pricing](https://docs.x.com/x-api/getting-started/pricing) and account terms before using it. Set a spending limit at the provider and keep automatic credit refills off.

- To stay off, keep `ENABLE_X_SOCIAL=false` and `X_DAILY_POST_LIMIT=0`.
- If you choose to pay for it, configure your own `X_BEARER_TOKEN`, `ENABLE_X_SOCIAL=true` and a daily limit of 100 to 10,000 posts in multiples of 100. **100 allows one request per UTC day.**
- Before each [recent search](https://docs.x.com/x-api/posts/search-posts-recent), Pip reserves a full 100-post page in `runtime/evidence/x-usage.sqlite3`. Empty, partial, failed and timed-out requests consume their reserved allowance. A locked or unreadable ledger blocks requests. This cap covers processes sharing that file on this machine. Deleting the ledger or starting from another installation resets that local protection.
- X searches use exact mints and exclude reposts. A paginated, oversized or incomplete response provides no positive evidence. Rate limits and rejected credentials pause further requests. Do not share the bearer token in chat or commit the private file.

After editing `.env`, restart the watch-only scanner with swap authorization closed. Keep exports, tokens, personal logins and wallet secrets out of chat and shared archives. No evidence setting authorizes a wallet.
