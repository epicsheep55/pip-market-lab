> **Design archive.** This describes the original desktop application. The [public build](../../../README.md) starts offline and blocks wallet access through its CLI. Configurations, historical counts and optional provider requirements may differ. Do not enter credentials for the demo.

# Save your swap records

Double-click **Export Ledger.cmd** or run `.\Pip.cmd export-ledger` in the project folder. Pip prints the file location and receipt count. No wallet unlock or network request is needed for the export. If there are no archived receipts, it creates no CSV.

On Windows, the CSV is in `%LOCALAPPDATA%\PipMarketLab\exports`. Each export creates a new file with every record available when it starts. **Do not add together successive exports.** Match rows by transaction signature to avoid counting a swap twice. Import signatures, mint addresses, slots and atomic amounts as text in spreadsheet software so the last digits stay intact.

## What the numbers mean

| Columns | Interpretation |
| --- | --- |
| `signature`, `slot`, `mint`, `token_program`, `usdc_mint` | Identifiers for matching transactions and assets. Token symbols are excluded because they can be misleading. |
| `block_utc`, `reserved_utc`, `recorded_utc` | Blockchain time when available, local order reservation time and local booking or archive time, all in UTC. If block time is missing, verify it separately. Recovery may occur much later. |
| `outcome`, `requested_action`, `halted_stop` | A finalized swap or a confirmed failed transaction. An unsuccessful attempt records its fee with zero token and USDC changes. The stop flag identifies protective exits attempted during a drawdown halt. |
| `token_delta`, `usdc_delta`, `sol_delta` | Signed wallet changes. Positive means received, negative means spent. Atomic units and lamports appear alongside the full amounts. |
| `fee_sol`, `rent_debit_sol` | Network fee and account rent shown separately. Negative rent indicates a refund. Both are already reflected in the SOL change. |
| USD marks, estimates and `book_exit_pnl_usd` | Approximate dollar amounts using the trading book’s recorded rates. Gross swap value excludes network costs. The exit result is Pip’s internal calculation. |
| `ils_per_usd`, `fx_source`, `gross_ils`, `fee_ils`, `tax_cost_basis_ils` | Blank worksheet fields for your verified exchange-rate source and accounting records. A blank value means unknown. |

## Keep a complete history

Only finalized transactions reconciled by this version of Pip enter this archive. Open positions, pending or expired attempts, previous versions, simulations, direct wallet transfers and Binance deposits, withdrawals and trades require separate records. Keep funding receipts and your wallet addresses separately. Review the [wallet and Israeli recordkeeping guidance](WALLET.md#before-moving-money-out) with a qualified professional before relying on these estimates.

The private archive is stored under `%LOCALAPPDATA%\PipMarketLab\trade-archive` alongside a marker in the parent folder named `trade-archive.created`. On other systems the application folder is `~/.local/share/PipMarketLab`. The private folder is separate from the dashboard and project package. **The archive and CSV files are unencrypted.** Transaction signatures can reveal public wallet activity. Protect exported files, keep an encrypted backup and share only the necessary records. Never send a copy of the entire wallet folder to anyone.

If the archive cannot be written, the journal keeps the order pending. Check free space, preserve existing records and use [reconciliation](OPERATIONS.md#reconciliation) before any new order. Reprocessing an identical, previously recorded signature produces only one row. A conflict or damaged record requires investigation. Deleting a database, marker or journal to clear an error can leave you with an incomplete history.
