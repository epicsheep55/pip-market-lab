> **Design archive.** This describes the original desktop application. The [public build](../../../README.md) starts offline and blocks wallet access through its CLI. Configurations, historical counts and optional provider requirements may differ. Do not enter credentials for the demo.

# Pip research in Codex

[Quick start](../README.md) · [GMGN registration](GMGN.md) · [Coverage](EVIDENCE.md) · [Uptime](UPTIME.md)

The installed setup uses two user-level MCP connections with explicit tool lists. These settings apply to Codex under the current Windows user. The source bundle contains no Codex user configuration or keys. Keep this installation in place. If you move the app, update the Python and script paths below.

| Server | Permitted calls | Scope |
| --- | --- | --- |
| `jupiter_research` | `price_get`, `tokens_search` | Official [Jupiter MCP](https://developers.jup.ag/docs/ai/trading-mcp). Ask for public token metadata and prices. |
| `pip_gmgn` | `pip_health`, `pip_latest_votes` | Reads local scanner health counts and recent public token ballots. It excludes wallets, account amounts and raw narrative text. |
| `pip_gmgn` | `gmgn_token_research` | A local adapter to GMGN’s documented read API. Only send a public Solana mint. Needs your query key. |
| `pip_gmgn` | `jupiter_quote_check` | Compares two unsigned Jupiter quotes at 0.50 USDC without a trader address. This is illustrative. |

These tools cannot open a wallet, authorize a transaction, transfer funds, submit a signature, edit a setting or start a process on request. Codex itself may have other tools. An MCP allowlist only limits the named connection. Keep account keys and recovery information out of every chat.

## Try it

- “Check Pip’s health. How many current processes have actually voted?”
- “Show me the last three reviews. Which vetoes blocked entry?”
- “Look up this public token mint on Jupiter and compare it with the read-only GMGN history.”

If a running chat has not picked up the settings, start a fresh Codex chat or reopen Codex. You can check the two registrations with `codex mcp get jupiter_research --json` and `codex mcp get pip_gmgn --json`. The public scanner also works independently of the Codex connections.

## Moving or reinstalling

Pip’s Windows launchers first prepare the private Python environment. Replace the example paths below with the new installation folder. Update only these two entries in the [Codex configuration](https://developers.openai.com/codex/mcp/). Avoid duplicate entries and never add a wallet or an API credential to this file.

```toml
[mcp_servers.jupiter_research]
url = "https://mcp.jup.ag"
enabled_tools = ["price_get", "tokens_search"]
startup_timeout_sec = 15
tool_timeout_sec = 12

[mcp_servers.pip_gmgn]
command = 'C:\Pip\.venv\Scripts\python.exe'
args = ["-I", "-B", "-X", "utf8", "-u", 'C:\Pip\codex_research.py']
cwd = 'C:\Pip'
enabled_tools = ["pip_health", "pip_latest_votes", "gmgn_token_research", "jupiter_quote_check"]
startup_timeout_sec = 15
tool_timeout_sec = 18
```

To remove the integrations, run `codex mcp remove jupiter_research` and `codex mcp remove pip_gmgn`. Removing an MCP entry does not stop the scanner or revoke a GMGN credential. Use **Stop Pip.cmd** separately and revoke keys in GMGN when appropriate.
