> **Design archive.** This describes the original desktop application. The [public build](../../../README.md) starts offline and blocks wallet access through its CLI. Configurations, historical counts and optional provider requirements may differ. Do not enter credentials for the demo.

# GMGN research in Pip

[Back to Pip](../README.md) · [How votes work](DESIGN.md) · [Wallet guide](WALLET.md)

GMGN adds creator leads and counts of large and tagged holders. Pip’s GMGN connector only requests information about public tokens and creators. It has no transaction or transfer method. The scanner and Jupiter quotes work with GMGN off.

**Check the free tier before moving funds.** On 23 December 2026, the signed-in [GMGN API Management page](https://gmgn.ai/ai?chain=sol&tab=api_management) blocked creation of a read-only key below $100 and said it refreshes assets hourly. This was an account balance condition. No subscription was purchased. Check the current requirement for your own account, which assets count, custody, fees and withdrawal options directly with GMGN.

Money held at GMGN is separate from the Solana address Pip manages. **The $10 budget cannot cover this $100 balance condition.** Leave GMGN off and do not deposit funds solely to unlock the key. Missing data stays unknown.

## Connect on Windows

1. Open **Connect GMGN.cmd**. Use its link to [GMGN’s official API management page](https://gmgn.ai/ai?chain=sol&tab=api_management). Check the [service terms](https://gmgn.ai/static/tos.html), eligibility and any plan charges for your account. If your region or account lacks query access, leave GMGN off.
2. Create a **query-only API key**. Limit access to your own public IPv4 address where required. If asked for a registration public key, use **Copy public key** in Pip and paste that entire public block into GMGN, including the first and last lines. Pip creates it separately and keeps only the public part. See [GMGN registration guidance](https://docs.gmgn.ai/index/generate-public-key).
3. Keep the API key private. Paste **only the GMGN API key** into Pip’s masked field, confirm the permission and choose **Save for this Windows user**. Never put a wallet recovery phrase, private key, exchange credential or API key into chat. Pip’s checkbox records your choice. It cannot inspect the permissions GMGN granted.
4. Check **GMGN** on the dashboard after the next scan containing a fresh candidate. A successful lookup shows `sampled`. No credential is needed for the rest of the public scanner.

Windows protects the local credential under your user profile. Software running as you may still be able to read it. Choose **Forget saved key** to remove that local copy. Also revoke it on GMGN to end provider access. Clear any separate environment override you set.

For manual configuration, use `ENABLE_GMGN=true` and `GMGN_API_KEY` in a private local `.env`. Leaving `ENABLE_GMGN` blank lets the Windows credential manager in Pip supply the saved key. An explicit `false` turns off GMGN. Keep `.env` out of source control and shared archives.

## What reaches the voters

Pip uses [GMGN’s query API](https://docs.gmgn.ai/index/gmgn-agent-api), following the [official HTTP client](https://github.com/GMGNAI/gmgn-skills/blob/main/src/client/OpenApiClient.ts) and [authentication fields](https://github.com/GMGNAI/gmgn-skills/blob/main/src/client/signer.ts). The only allowed host is `openapi.gmgn.ai` over HTTPS. Every request uses the `sol` chain. The query key goes in a request header, never the URL.

| Read-only route | Evidence | Limitation |
| --- | --- | --- |
| [GET /v1/token/info](https://github.com/GMGNAI/gmgn-skills/blob/main/skills/gmgn-token/SKILL.md) | Exact mint, reported creator, primary pool, tagged and large holder counts | Holder counts say nothing about recent net buying. Whale Tracker still uses the trade tape. |
| [GET /v1/user/created_tokens](https://github.com/GMGNAI/gmgn-skills/blob/main/skills/gmgn-portfolio/SKILL.md) | Creator launch counts, prior mint addresses and creation times | Published results can be truncated. Pip checks up to three earlier launches against independent sources. |
| [GET /v1/user/wallet_activity](https://github.com/GMGNAI/gmgn-skills/blob/main/skills/gmgn-portfolio/SKILL.md) | Most recent page of up to 20 sales by the reported token creator | A missing sale in this sample cannot establish a clean history. |

The connector sends the candidate’s public mint address and the public creator address returned by GMGN. It does not query your trading wallet. The MCP lookup returns a limited summary. Token marketing text and provider error messages stay out of the response.

- A disagreement about the creator invalidates a favorable creator record. Existing adverse flags survive.
- For a matched creator, Pip counts USD sales by distinct transaction signature. It flags at least $250 sold in the last five minutes on the current token, or within the first five minutes of a sampled prior launch. This is a risk signal. It cannot prove intent.
- A GMGN score, an empty page or a low holder count cannot generate a clean-history vote. A favorable result from this path needs a complete bounded launch list, matching RugCheck reports and corroborating finalized Solana activity. Prior adverse evidence can still block a trade when coverage is incomplete.
- GMGN adds no vote and cannot override either veto or change the 10-of-12 rule.

## Limits and troubleshooting

GMGN’s [API guide](https://docs.gmgn.ai/index/gmgn-agent-api) requires IPv4. Pip uses IPv4 specifically for connections to the official GMGN API host and validates its TLS certificate. If your network has no usable IPv4 route, leave GMGN off. An IP allowlist may need updating if your provider changes your public address.

One lookup takes at most three GMGN requests. `GMGN_MAX_REQUESTS_PER_MINUTE` defaults to 18, with a range of 1–30 per long-lived HTTP client. Each client also paces requests by route weight. The scanner and Codex can run in different processes, so their local counters are separate. Provider limits apply across usage. These local caps do not set a billing limit.

| Status | What it means |
| --- | --- |
| `off` or `query key needed` | No authenticated query took place. |
| `sampled` or `partial` | Review coverage for each field. A successful query can still yield a NO. |
| `creator mismatch` | The provider identities disagree. Pip withholds a clean creator vote. |
| `local minute cap` or `rate limited` | Pip waits for local capacity or the provider’s reset. It does not immediately retry. |
| `access denied` | Check permissions, IP allowlist, account eligibility and current plan. A corrected key can recover a failed authorization. Leave regional restrictions in place. |
| `stale response`, `invalid response` or `provider unavailable` | Check time synchronization and network availability. Missing facts remain unknown. |

The [official field guide](https://github.com/GMGNAI/gmgn-skills/blob/main/skills/gmgn-dev-score/references/fields.md) describes launch-list truncation and transaction sampling. Run `python -m unittest tests.test_gmgn` from the project’s Python environment to check the connector with offline fixtures. Those checks do not establish account access, trading performance or continuous availability.
