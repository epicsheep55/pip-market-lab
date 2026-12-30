> **Design archive.** This describes the original desktop application. The [public build](../../../README.md) starts offline and blocks wallet access through its CLI. Configurations, historical counts and optional provider requirements may differ. Do not enter credentials for the demo.

# Your Solana wallet and Binance

[Pip home](../README.md) · [Recovery and transaction checks](OPERATIONS.md)

**You control withdrawals.** Pip can create a separate Solana wallet and, after your local approval, sign automatic swaps. It has no withdrawal button. You retain control through a compatible wallet app that can recover the same Solana address. Test recovery while the balance is zero.

**Keep the wallet empty until recovery works and the signing code has been independently reviewed.** The $10 ceiling and position limits are software rules. Anyone with your signing key or recovery words can spend the whole balance. A crash, lost liquidity or failed transaction can prevent a stop from selling. Even a successful sale can fill below the trigger price.

## What you do yourself

1. Use a trusted private computer. Turn off screen sharing and recording. Once Pip is installed, you can disconnect from the internet for setup. Double-click **Wallet Setup.cmd**. At the folder prompt, type **B**, press **Enter**, and select a private backup folder, preferably on a removable drive. Avoid cloud folders. Opening the launcher alone creates no wallet. Set a unique passphrase with at least 16 varied characters.
2. Handwrite the **24 new words** in order and verify the four requested words. Pip displays the phrase once. Keep the paper offline. Store the encrypted backup and its passphrase separately. Never send these secrets to chat, support, a website or an AI tool. Pip needs no Binance login, exchange API key or existing wallet phrase.
3. Record the **verified public Solana address** shown after setup succeeds. With the backup attached, double-click **Verify Recovery.cmd**. Compare the full address with your record and disconnect the backup drive.
4. **Test independent recovery while empty.** One compatible option is the [official Phantom app](https://phantom.com/download). Follow its [recovery instructions](https://help.phantom.com/articles/15079894392851) privately in the verified app. Use the new trading wallet's words only. Pip uses the [first standard Solana account](https://help.phantom.com/articles/12988493966227), `m/44'/501'/0'/0'`. The encrypted file passphrase is separate. Compare the entire Solana receive address with Pip's record. **Stop if they differ.** Avoid connecting this wallet to other services.

### Passphrase help

- For a fresh wallet, a password manager can generate six random words. You can also use [EFF’s method with dice](https://www.eff.org/dice). Use at least 16 printable characters with at least six different characters. The terminal leaves the line blank while you type.
- Setup keeps the selected folder through three tries if the new entry is too short, too repetitive or the two entries differ. An empty entry cancels. Pip creates the recovery words only after the passphrase passes both checks.
- After setup, **Verify Recovery.cmd** checks the two encrypted files and your passphrase. It cannot test your handwritten words. Two files on the same drive can be lost together. Keep the paper copy offline somewhere safe. To create another encrypted backup, attach a private removable drive, run `.\Pip.cmd backup` and select a new folder there. Verify the new copy before you disconnect it.
- If a setup attempt ended unexpectedly, preserve any existing files, leave the wallet empty, and check the two copies before starting again. Opening setup a second time cannot change the passphrase of an existing wallet.

## Check the wallet without authorizing trades

**Wallet Balance.cmd** unlocks the wallet locally to verify the public address, finalized native [USDC on Solana](https://developers.circle.com/stablecoins/usdc-contract-addresses) and native SOL. It estimates their combined USD value before other positions. It cannot authorize an order or set a profile. Keep the address private when sharing support information.

The [local fee calculator](http://127.0.0.1:8765/funding) compares both profiles using example figures or your own estimates. Its initial **Net balance** selection changes only the estimate. It cannot see your exchange account, change the wallet or enable trading. Include conversion costs, every withdrawal fee and any test costs when checking total exposure. The calculator uses the lower of your available amount and $10 as its spending limit. The signer sees only the balance that reached the wallet.

## Which prompt am I seeing?

| On screen | What to do |
| --- | --- |
| **Choose 1, 2, 3 or X** | **X** cancels this request. **1** requires at least $8.50 after fees. **2** uses the original voters with the available balance. **3** uses the [experimental replacement voters](MARKET.md) on the established balance profile. Both can lose the entire wallet without a daily pause. |
| **Wallet passphrase** | Enter the password you created for this wallet privately on your computer. No characters appear while you type. Never use recovery words here. |
| **Local confirmation** | Check the wallet, amounts and limits. Press Enter on a blank line to cancel. Typing one entire approval line exactly as displayed authorizes repeated real swaps. The words “NO PAUSE” alone do not authorize a session. |
| **Wrong password or cancelled** | A failed unlock or mismatched approval does not start a session. Once that attempt has closed, reopen **Start Swaps.cmd** to review again. Keep your existing wallet and backup. |
| **Wallet not connected** | This status can persist until local approval. It gives no information about funds deposited outside Pip. Use **Wallet Balance.cmd** after closing the authorization window for a read-only check. |

If the window closes after you gave approval, check the wallet session and any outstanding receipts before restarting. An order submitted before the window closed may still complete.

## Two first-funding profiles

**Start Swaps.cmd** is a separate real-money launcher. It offers **1** for fixed limits, **2** for net balance, **3** for market votes with existing net balance and **X** to cancel. All trading choices require your local confirmation every session. You can still press Enter at the final confirmation to cancel. Chat and the dashboard cannot authorize trades. The first successful funding confirmation fixes the profile and starting capital. An existing funded ledger cannot switch profiles.

| Check | 1 · Fixed limits | 2 · Net balance |
| --- | --- | --- |
| Starting value | Both valuations must be $8.50 to $10. | The first confirmed market value after fees sets the limits. Both valuations must be at most $10. |
| Minimum purchase | $0.50 | 5% of starting capital, rounded **up** to the next cent if needed. |
| Maximum total cost per purchase | The lower of $1 and 10% of current managed equity. | The lower of 10% of starting capital rounded **down** to cents and 10% of current managed equity. |
| Account loss pause | Below $8.50, all swaps pause for at least 24 hours by default. You can allow only protective stops during that pause for one session. | **No account-wide loss pause.** Repeated losses can consume the entire balance. |

Both valuations include SOL at market price. One uses the market price of USDC, the other counts $1 per USDC. Both profiles require at least 0.01 SOL initially and enough USDC for the minimum purchase. Fees and token account rent count toward the purchase cap. The minimum purchase must fit alongside a 0.00505 SOL reserve. Net balance checks this at first approval too. If the reserve would shrink a larger approved target, net balance can use [measured costs](DESIGN.md#small-orders) for both possible token accounts within the same cap. Even a wallet that passes the initial checks may never qualify for a trade.

Both profiles keep the 10-of-12 vote, both vetoes, three-position limit, return quote checks and individual 15% stop triggers. A stop cannot guarantee a sale or limit the actual loss to 15%. Later deposits do not automatically increase buying power. One local authorization can permit many swaps. Keep swaps off during setup and recovery.

## Binance and other services

**Binance, GMGN and Pip hold separate balances.** GMGN supplies optional research. Its [access conditions](GMGN.md) can exceed the entire trading budget. Jupiter supplies quotes and swap instructions. Pip cannot draw from Binance. Fiat, USDT, bridged coins and USDC on another network do not count as settlement cash.

Binance has [announced Solana USDC support](https://www.binance.com/en/support/announcement/detail/eb0f1820694f46f28b85424971014e87). This does not establish availability for a specific Israeli account. Check its current [deposit rules](https://www.binance.com/en/support/faq/detail/115003764971), [withdrawal rules](https://www.binance.com/en/support/faq/detail/115003670492), [minimums and fees](https://www.binance.com/en/fee/cryptoFee) for the exact token and network. Unavailable networks, wrong addresses, missing required memos or amounts below the minimum can prevent credit. SOL is also needed for [network fees](https://solana.com/docs/core/fees).

## Before moving money out

1. Run **Stop Swaps.cmd**. Wait for the wallet session to close. Closing the browser alone leaves an authorized session running. Stopping submissions leaves existing positions open and stops automatic exits.
2. Check outstanding transactions. For an unresolved signature, follow the [reconciliation procedure](OPERATIONS.md#reconciliation). A pending transfer may still settle. Avoid duplicate submissions.
3. Check holdings in the independently verified wallet app. An unrealized gain is not available USDC. A position may have no liquid exit. [Phantom’s guide](https://help.phantom.com/articles/5530158379539) explains exchange transfer requirements.
4. Check balances and keep receipts. **Export Ledger.cmd** creates a [private CSV](LEDGER.md) of recorded swaps. Keep your exchange and external transfer history separately. Moving a managed token externally can put Pip's records out of sync. A withdrawal from managed cash reduces equity. It can trigger a pause below $8.50 only on the fixed profile. Later deposits do not automatically restore the budget. Leave swaps off until the records match.

**Returning crypto to Binance and withdrawing shekels to a bank are separate steps.** Check available cash-out options with your account and bank. Keep wallet addresses, transaction signatures, dates, amounts, fees and ILS values. [Israel Tax Authority position 91/2021, page 39](https://www.gov.il/BlobFolder/news/sa301225-3/en/ReportStation_2025_1.pdf#page=39) treats crypto-to-crypto swaps as disposals. Ask an Israeli tax professional how this applies to you.
