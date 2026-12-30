> **Design archive.** This describes the original desktop application. The [public build](../../../README.md) starts offline and blocks wallet access through its CLI. Configurations, historical counts and optional provider requirements may differ. Do not enter credentials for the demo.

# Operating and recovering Pip

[Quick start](../README.md) · [Decision rules](DESIGN.md) · [Verification](VERIFICATION.md)

## Common situations

| What you see | What it means and what to do |
| --- | --- |
| Wallet not connected | The $10 figure is a software ceiling. There is no verified balance in this view. The scanner can continue without a wallet while the computer is awake and online. |
| 12 online and fewer than 10 YES votes | Each process may vote YES or NO. Select a rule for its evidence. Without an eligible wallet session, Size Calc, Sniper and Exit Manager withhold approval. |
| Vetoed with 10 or 11 YES votes | Rug Filter and Risk Gate must both approve. Either one can block the entry. |
| No trade history | A vote or a quote does not move funds. A new position requires a matched, finalized receipt. History shows only recent records. |
| Missing creator or social evidence | Recent sales cannot establish a developer’s full history. X Sentiment and TG Scanner need independent post samples. A verified connection or channel member count alone cannot supply them. |
| Binance USDC or missing candles | Monitoring can continue with available data. Entries require fresh approved USD sources. A data provider can impose rate limits or regional restrictions. |
| Missing trade sample or HTTP 429 | Let the provider cooldown expire. Pip pauses follow-up requests and shows the missing evidence. Restarting repeatedly can worsen the rate limit. |
| Session offline with open positions | **No automatic exits.** Check holdings, finalized transactions and the last usable price. Decide how to manage the positions yourself. Keep sole control of the signer. |
| Waiting for a receipt | A transaction may already be on-chain. Never submit a replacement by hand based solely on a timeout. Follow the reconciliation section below. |
| Fixed profile in a drawdown | Below $8.50, the default pause blocks all swaps for at least 24 hours. It renews while below the floor. A separate local choice permits only protective stops during the pause. Extra deposits cannot clear a loss. |
| Net balance profile | There is no daily account loss pause. Per-position stops and all entry checks still apply. Losses can consume the entire balance. |
| Wrong profile | The first confirmed funding fixes the profile. A different selection fails on restart. Preserve the existing ledger and check the original choice. |
| No room for the minimum purchase | The cost ceiling must cover both the minimum USDC purchase and the reserve for fees and account rent. The live price of SOL affects this test. The account can remain idle even with enough votes. |
| No web page | Open Pip.cmd again. Check `runtime/mainnet/ui.json` for the current port or use Terminal.cmd. The server binds only to 127.0.0.1 on a port from 8765 through 8775. |
| New wallet window is unavailable | A local desktop with Python Tk is required for the one-time private display. Do not use a screen-sharing session. No credentials belong in the browser or this chat. |

## Reading the 12 votes

| Dashboard group | Roles |
| --- | --- |
| Research | Smart Money, Dev Check, Rug Filter, X Sentiment |
| Scanning | Volume Flow, Liq Hunter, TG Scanner, Migration |
| Execution | Size Calc, Sniper, Exit Manager, Risk Gate |

Risk Gate checks market conditions and remains one of the nine market voters. Seven market approvals with both vetoes clear are the minimum that could reach ten if all three wallet checks pass. This diagnostic never authorizes an entry. Older decisions retain the role names in use when the votes were cast.

## Commands

Run from the extracted folder in Windows PowerShell. The launcher installs pinned dependencies if needed. The scanner defaults to a 60-second pause between rounds and three detailed reviews per round. Network work takes additional time.

| Command | Result |
| --- | --- |
| `.\Pip.cmd web` | Start the guardian and supervisor if needed and open the local dashboard. |
| `.\Pip.cmd resume` | Resume public scanning unless you previously stopped Pip. [Uptime and recovery](UPTIME.md) explains sign-in and power requirements. |
| `.\Pip.cmd health` | Check guardian and supervisor identity, worker heartbeats, recent votes and data freshness. |
| `.\Pip.cmd connect-gmgn` | Open the local dialog for a query-only key. Follow [GMGN registration](GMGN.md). |
| **Connect Social.cmd** | Manage optional Telegram and Weir access locally. **6** sets the Weir cap to **0** by default, **25** or **50** free credits per UTC day. |
| **Check Social.cmd** | Run live checks of the configured bot identity and Weir permissions and usage. No post searches, Telegram update polling or trades. |
| `.\Pip.cmd export-ledger` | Export the private swap receipt history to a new local CSV. See [Ledger](LEDGER.md). |
| `.\Pip.cmd start --interval 60 --limit 3` | Start watch-only scanning without opening a browser. The interval is 30 to 300 seconds and the limit is 1 to 6. Options apply on a fresh start. |
| `.\Pip.cmd status` | Show the most recent terminal frame. Add `--json` for structured data. |
| `.\Pip.cmd dashboard` | Follow the terminal monitor. Add `--once` for one frame. Ctrl+C in this view ends only the display. |
| `.\Pip.cmd disarm` | Signal the wallet to stop while the scan continues. The emergency path uses Windows file commands before any Python dependency check. |
| `.\Pip.cmd stop` | Request a stop for the signer and scanner. Wait for confirmation before restarting or moving the files. |
| `.\Pip.cmd setup-wallet` | Create a new, dedicated local wallet with verified encrypted copies and a separate paper recovery phrase. |
| `.\Pip.cmd balance` | Unlock locally to verify the public address and check finalized USDC and SOL. It excludes other token holdings. |
| `.\Pip.cmd backup` | Make an additional verified encrypted copy in a new folder. |
| `.\Pip.cmd verify-backup` | Decrypt both copies locally and compare their public addresses. |
| `.\Pip.cmd restore-wallet` | Restore an encrypted wallet into an empty wallet location. Never overwrites one. |
| `.\Pip.cmd reconcile` | Check an unresolved signature. Cannot submit a replacement. |
| `.\Pip.cmd gas` | Manually account for a verified restoration of the original SOL fee reserve. No transfer or exchange occurs. |
| `.\Pip.cmd arm` | **Real funds, fixed profile.** Local confirmation required for each session. |
| `.\Pip.cmd arm-balance` | **Real funds, net balance profile.** No account-wide loss pause. Local confirmation required for each session. |

### Checking exposure and choosing a profile

Keep the wallet empty until you have [verified independent recovery](WALLET.md) and obtained an independent review of the signing code. **Wallet Balance.cmd** only verifies the public address and finalized SOL and USDC balances. It excludes trading positions from the displayed total. The [local estimate](http://127.0.0.1:8765/funding) compares both profiles without connecting to any account. It estimates gross costs against available funds and the $10 cap. The wallet can check only the net amounts it holds.

**Start Swaps.cmd** offers **1** for fixed limits, **2** for net balance or **X** to cancel. Opening the launcher or previewing a profile cannot authorize trades. Confirmations are local and apply to one session. Press Enter at the final prompt to cancel. Neither chat nor the dashboard can approve a session. The first successful funding check after confirmation fixes the profile and initial capital. Existing funded accounts must retain their original profile, including earlier fixed accounts.

- **1 · Fixed limits.** Both initial valuations must be between $8.50 and $10. Minimum principal is $0.50. Total entry cost cannot exceed the smaller of $1 and 10% of current managed equity. Below $8.50, the standard pause blocks all swaps for at least 24 hours. A separate choice for that session permits hard and trailing stops during the pause. New buys and profit-taking remain blocked.
- **2 · Net balance.** Starting capital is the first confirmed market value of SOL and USDC after external fees. The minimum principal is 5% of that value rounded up to whole cents. The all-in cap is the lower of 10% of that starting value rounded down to cents and 10% of current managed equity. There is no $8.50 floor or daily account loss pause. The first preview checks for sufficient USDC and space for the minimum purchase plus the reserve. The final check rejects changed balances or changed displayed terms.
- **Both profiles.** SOL is valued at market price. One calculation values USDC at market price and another counts $1 per USDC. Neither total may exceed $10 at first funding. At least 0.01 SOL is required initially. The USDC minimum must fit at both valuations. Entry cost includes fees and account rent. The minimum principal must fit alongside 0.00505 SOL inside the entry cap. This provisional allowance is separate from exchange charges. For a larger approved purchase that would otherwise be reduced, net balance can use [measured two-account rent](DESIGN.md#small-orders) and the maximum fee. Actual fees, rent, exit capacity, a return quote covering at least 95% of principal after network fees and the risk of immediately triggering a 15% stop are checked again before a buy.

A purchase still requires 10 of 12 votes, approval from both risk voters and one of three position slots. A 15% hard stop is a trigger. Illiquidity, price gaps, failures and outages can make actual losses larger. The wallet key controls all assets, including funds outside Pip’s managed budget. Later deposits do not automatically increase buying power.

On a subsequent session, compare the finalized balances with the managed amount, equity including marked positions, excluded amounts and any external reductions. Investigate stale prices or unexplained changes before authorizing. One approval can permit many orders until stopped. A closed browser does not end the wallet session. Keep the wallet terminal open for exits. A session can resume after a temporary data outage or cleared fixed-profile pause. A monitor restart invalidates authorization. The guardian cannot unlock the wallet.

**Stop Swaps.cmd** signals the signer to stop. Confirm the wallet terminal has stopped and check the last transaction. An in-flight submission may still settle. Existing positions remain open without automatic exits.

### Recovery and ledger integrity

The Windows wallet folder is `%LOCALAPPDATA%\PipMarketLab`. Linux uses `$HOME/.local/share/PipMarketLab`. The Windows launchers and desktop are the primary tested environment. The protected signing seed is stored in `wallet.json` using [PyNaCl SecretBox](https://pynacl.readthedocs.io/en/latest/secret/) and [Argon2id](https://pynacl.readthedocs.io/en/latest/password_hashing/). The derived Solana signing key is stored encrypted. The original 24 words are never saved by Pip and cannot be displayed again. Treat the passphrase, private files and paper backup as secrets. Python cannot guarantee immediate erasure of in-memory keys.

**The encrypted backup restores wallet control only.** It does not contain open-position costs, timers or pending signatures. After stopping the signer and verifying no submission is pending, back up the complete local ledger privately alongside a consistent recovery plan. Preserve `book.json`, `book.json.created`, `orders.json`, `orders.created`, the `receipts*.jsonl` history, `trade-archive/` and `trade-archive.created` together. They contain sensitive financial information. The receipt archive and CSV exports are unencrypted. Keep the passphrase separate from encrypted copies.

- With an intact backup and passphrase, use `restore-wallet` only at an empty destination. Check the public address against your offline record.
- With the new 24-word paper copy, recover through a trusted wallet that supports the [Solana account path](https://help.phantom.com/articles/12988493966227) in the quick start. The vault passphrase is not an extra seed word. A wallet created by an earlier build without a paper phrase still requires its original encrypted backup and passphrase.
- If a ledger is missing, corrupted or inconsistent, leave execution stopped. Compare the on-chain holdings, public transaction history and independent records before resuming. Do not delete lock markers, reset a halt or overwrite order history as a shortcut.
- A computer or application with access to an unlocked signing key may spend the wallet balance. Do not use this on a shared or untrusted computer. The loopback dashboard is unauthenticated and can show a shortened wallet label and financial details when available. Keep it local.

### Reconciliation

A pending public signature is saved before a single broadcast attempt. A timeout does not mean the transaction failed. No additional orders are allowed while its outcome is unresolved.

1. Keep the existing ledger intact. For a long delay, let the session stop, or stop it locally.
2. Check the public signature and address on a trusted [Solana explorer](https://explorer.solana.com/). Never enter a private key or phrase to look up a public transaction.
3. Use `.\Pip.cmd reconcile`. The tool can apply a matching finalized receipt once, report failure, or keep the order pending. An explicit expiry check also requires an expired block height, missing signature and transaction records, and unchanged balances. Expiry uses a common finalized slot from [getEpochInfo](https://solana.com/developers/docs/rpc/http/getepochinfo) as a minimum for the status and balance checks. A delayed or missing response leaves the order pending.
4. If any information conflicts, leave the signer off. Do not assume that a transaction failed just because one RPC provider cannot find it. Review the result before considering a new session.

### SOL reserve

New funds deposited after activation do not increase the budget. The optional `gas` command can recognize a **previously restored** SOL balance only within the initial gas allowance, at most 0.03 SOL. It permanently removes at least the same USD value from managed USDC. It requires an established, unfrozen, fully priced account, a fresh balance read and manual confirmation. There is no automatic SOL conversion, deposit or withdrawal.

## Optional evidence

Use **Connect Social.cmd** for [voluntary Telegram submissions](FREE_SOCIAL.md#member-mode-for-public-token-discussions). **M** sets up group-only collection on the dedicated bot. **D** adds direct opt-ins without a group invite. It can clear the bot’s private queue. **U** restores group-only access. **9** shows the participation notice and bot name privately. **8** stops collection. For the separate Guest Mode option **7**, Telegram may require a Fragment username. Stopping Guest Mode also requests deactivation at Telegram.

The public monitor needs no configuration file. For Windows social connections, follow [private setup](FREE_SOCIAL.md). A saved Weir key still needs a nonzero allowance. The cap, reservations and cooldown persist across restarts in this installation. Searches have a maximum of three pages, subject to the [free credit rules](FREE_SOCIAL.md#weir). Pip waits at least 30 minutes between samples and can wait longer. Pausing searches still allows read-only identity and usage checks.

In the dashboard, open **Checks** and select **X** or **Telegram**. Compare the connection, allowance or group collection status with actual coverage for the token. The scanner can reuse a connection result for ten minutes. Leave secrets, private messages, group IDs and screenshots of sensitive details out of chat.

For manual configuration, use `.env.example` as a reference and keep `MODE=watch`. Restart the scanner after editing `.env`. Manual provider settings override the corresponding saved profile. Never store wallet keys, passphrases, recovery words or Binance credentials there.

| Setting | Meaning |
| --- | --- |
| `SOLANA_RPC_URL` | A trusted HTTPS Solana mainnet RPC endpoint. Also enables an extra mint, supply and holder check. Failed cross-checks veto the candidate. An actual swap always needs verified mainnet RPC access, using the public endpoint if blank. |
| `CREATOR_RPC_URL` | An optional dedicated endpoint for deeper creator checks. It may consume paid quota. See [evidence coverage](EVIDENCE.md). |
| `ENABLE_GMGN`, `GMGN_API_KEY` | Use **Connect GMGN.cmd** for the protected Windows setting. Manual overrides take precedence. See [GMGN](GMGN.md) and [Codex](CODEX.md). |
| `ENABLE_X_SOCIAL`, `X_BEARER_TOKEN` and `X_DAILY_POST_LIMIT` | Explicit opt-in for [recent X posts](https://docs.x.com/x-api/posts/search/quickstart/recent-search). Queries may cost money. Set a provider spending limit. The local default is zero. A request reserves 100 posts from the UTC day’s allowance, including on failure. |
| `ENABLE_X_EXPORT` | Authorized rolling public post sample at `runtime/evidence/x.jsonl`. Use only one X source at a time. |
| `ENABLE_TELEGRAM_EXPORT` and `TELEGRAM_CONSENT_CONFIRMED` | Require both flags for an authorized rolling public feed at `data/telegram.jsonl`. Never import private conversations or a Telegram Desktop archive. Choose either this feed or polling a dedicated bot. |
| `ENABLE_GROK_REVIEW`, `XAI_API_KEY`, `XAI_MODEL` | Optional paid [Grok review](https://docs.grok.com/developers/rest-api-reference/inference/chat-completions) inside Rug Filter for otherwise approved live candidates. A review can veto. It cannot override a NO. Up to four attempts per rolling hour per local runtime. Invalid replies, missing required settings or exhausted allowance block that approval. |

Both rolling exports require a coverage header with `type` set to `coverage`, Unix seconds `from` and `through` covering at least ten minutes, and `events` matching the following record count. The Telegram header must affirm both `public` and `consented` as true. Use only sources you have permission to process. Keep these files private and out of shared archives.

Public votes work without paid services. The local `data/observations.json` may contain a `smart_wallets` array of Solana addresses and a `creators` object keyed by deployer. Creator rows use `as_of` in Unix seconds and verified integer `rugs` and `dumps` counts, no older than a day. Never substitute zero for an unknown value. Legacy combined social totals cannot replace the two source-specific votes. Protect all evidence files from untrusted writers.

## Inspecting the system

The watch-only dashboard reads `runtime/mainnet/status.json`, `guardian.json`, `supervisor.json`, `market.json` and recent `decisions.jsonl` entries. `progress.jsonl` records health transitions and scan progress. `voter_events.jsonl` records individual restarts. `report.html` is a local snapshot. `account-view.json` and `execution.jsonl` appear when a wallet session publishes state. A current heartbeat, recent wallet marks and active session locks are separate checks. The dashboard and terminal monitor cannot sign. The [40,000× benchmark](http://127.0.0.1:8765/benchmark) is a passive comparison with no effect on votes, transaction sizes, exits or authorization.

The web history reads the most recent 80 decisions. The wallet view retains up to 256 recent fills and equity points. Do not treat these counters or rolling journals as complete lifetime or tax records. If you want Codex to review a run, ask in this workspace. No external notifications are configured.

## Checking performance without orders

The [follow-up guide](PERFORMANCE.md) explains the rolling counters, the separate fixed-window study and what would constitute a real result. The local command below reads one existing decisions file. It never opens a wallet or places orders.

```powershell
.\.venv\Scripts\python.exe -B -m core.outcomes .\runtime\mainnet\decisions.jsonl
```

Use `--since` and `--until` with UTC timestamps ending in Z for a fixed window. Check the time range before comparing runs. The log rotates. This command sees recorded reviews only, with less price coverage than the in-memory study.

## Testing without spending anything

```powershell
.\Pip.cmd --help
.\.venv\Scripts\python.exe -B -X utf8 -m unittest discover -v
```

The test suite uses fixtures, disposable directories and fixed public test vectors. A separate `.\Pip.cmd demo` performs an offline replay. `.\Pip.cmd once` is an isolated dry run with public observations and a clearly marked mock preview if discovery is unavailable. They write to separate folders. Neither can reach the signer. The normal scanner never converts a mock into a live signal.

### Reading a wallet disconnect

A running scanner can outlive a closed wallet session. Check the last session notice before relying on automatic exits. A missing status means that the file was empty, missing or unreadable. A heartbeat notice means the time was missing, invalid, in the future or more than ten seconds old. A state notice means one monitor did not report that it was running. The other messages distinguish a change of session from a missing identity or process lock. Older generic notices cannot identify the failed check.

These categories explain a refusal after it happens. The wallet still closes immediately. It never trusts a cached heartbeat, reconnects itself or bypasses the local authorization step. Verify any pending transaction and open positions before deciding whether to start a fresh session.
