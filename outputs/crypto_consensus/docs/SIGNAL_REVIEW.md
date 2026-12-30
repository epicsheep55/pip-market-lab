# Where the last two votes can come from

**10 of 12 YES votes, including Rug Guard and Risk Gate, are necessary for a purchase.** The wallet checks the final size, route, balances, fees, account deposits and resale value independently. A vote cannot guarantee an exit or a profit.

Consider a $0.62 review with eight YES votes including Volume Flow, Sniper and both risk voters. Smart Money, X, Dev Check and TG Scanner have all voted NO. Any two can close the gap **on the same fresh review** if the other eight stay positive. The order size can change when a third large buyer arrives. A quote for $0.62 cannot clear a new $0.82 plan.

## Smart Money

[GMGN](https://docs.gmgn.ai/index/wallet-radar) follows selected wallets. [Birdeye](https://birdeye.so/data-api/blog/detail/smart-money-copy-trading-birdeye-data) describes combining wallet history with observed trades. Pip measures buying by watched or large market participants. A large purchase alone provides no proof that the buyer has a profitable track record. Addresses can also share a controller.

[CoinGecko](https://docs.coingecko.com/reference/pool-trades-contract-address) returns up to 300 recent trades. Busy markets can fill that page in less than five minutes. Pip can extend the sample in memory only from consecutive valid, fully populated pages for the same market. It checks the exact shared interval, at least five common transactions, block slots, direction, amounts, wallet identity and original times. It keeps at most nine pools and 900 fills per pool, with at most 75 seconds between observations. A gap, provider change or partial page breaks continuity. Conflicting versions prevent a positive reading. A different feed cannot fill a thin sample. Saved fills never provide current sale proof or a price.

Pip checks for at least three qualifying buyers, at least $750 net buying and at most half of the positive flow from one wallet. Creator-related transactions cannot provide independent support. Volume Flow applies separate buy pressure, baseline and churn checks. Among comparable volume surges with at least $3,000 volume, the funded scanner prefers those with at least $25 per trade on average. This ranks tied leads. Smaller trades can still qualify. When the primary provider limits requests, a current, priced backup can free a primary read for another equally ranked pool. Priority rechecks keep their turns.

## Dev Check

[Pump fee sharing](https://github.com/pump-fun/pump-public-docs/blob/main/docs/instructions/CREATOR_FEE_SHARING.md) can leave the creator field pointing to a fee distribution account. Dev Check first validates that exact address against the mint, the program and the canonical pool. On supported Token-2022 launches it can use two spare public reads to find a finalized [creation instruction](https://github.com/pump-fun/pump-public-docs/blob/main/docs/instructions/COIN_CREATION.md) and verify the mint, signatures, creator argument, exact program accounts and mint initialization. It refuses uncertain variants. A fee recipient, transaction payer or name match alone never identifies the creator.

The identity can be used on a later inspection of that same market for up to 24 hours in the current process. A strong candidate can receive one recheck behind already scheduled creator and X work. Warnings on either address survive. The local index can report risk. Only a fresh history review can clear it. [Solana signature pages](https://solana.com/docs/rpc/http/getsignaturesforaddress) still need transaction details, and the public reader shares a budget with other checks. At six spare details per 30-second scan, a page of 853 transactions alone takes roughly 71 minutes under ideal conditions. A token can leave the shortlist before that. A missing history means NO.

## X

[Axiom](https://axiom.trade/blog/crypto-twitter-monitor) monitors public posts for contract addresses. Pip asks Weir for the exact Solana mint, filters duplicates and checks independent authors over two comparable five-minute windows. A link or a ticker is insufficient. Nine market votes take priority for a search. Select eights can qualify under the [free credit rules](FREE_SOCIAL.md#weir). Incomplete pagination, rate limits and missing receipts never add a vote.

A complete qualifying sample can break a tie between equally promising search candidates for at most 75 seconds. Its original timestamps and market identity remain binding. Reuse still needs a new market snapshot, a fresh quote, another Telegram comparison and another ballot. The server's wait period persists across restarts. Pip keeps unconfirmed page costs reserved.

## Telegram

[Telegram member counts](https://core.telegram.org/bots/api#getchatmembercount) say nothing about which people wrote original posts. The optional direct intake lets people submit their own comments privately to the dedicated bot with [explicit permission](https://telegram.org/tos/bot-developers#4-3-data-scraping). They do not need a group owner to invite the bot. Open **Connect Social.cmd** and choose **9** for the local instructions. Pip never posts invitations or joins groups. Direct submissions cannot add a token to discovery.

The app reports the length of the current window and participation in both halves. It can handle valid private topics and withdrawals. A verified enrolled group takes precedence. Pip keeps the two sources separate. A complete ten-minute observation needs a prior baseline and at least ten recent independent contributors, with a new original within 120 seconds. Growth, bot, duplication and cross-source checks still apply. With zero participation the vote remains NO.

## How to verify

Run the offline tests from the project directory with a test interpreter containing the project's dependencies.

```text
python -m unittest tests.test_signal_search tests.test_attributed_flow tests.test_evidence_schedule tests.test_launch_origin tests.test_telegram_participation tests.test_small_wallet_routes
```

The tests exercise synthetic data, a temporary credit journal, and unsigned wallet checks. The live desk should show twelve fresh ballots, no unresolved orders and healthy data sources. A wallet price movement by itself is not a trade. Look for a confirmed settlement in the trade history.
