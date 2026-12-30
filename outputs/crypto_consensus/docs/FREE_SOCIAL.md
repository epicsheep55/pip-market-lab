> **Design archive.** This describes the original desktop application. The [public build](../../../README.md) starts offline and blocks wallet access through its CLI. Configurations, historical counts and optional provider requirements may differ. Do not enter credentials for the demo.

# Optional social research on Windows

[Back to Pip](../README.md) · [How Pip evaluates evidence](EVIDENCE.md)

**New installations start disconnected with a daily Weir cap of zero.** Public Telegram counts show audience size. They cannot earn a YES from TG Scanner. Group contributions, direct submissions and Weir searches each need separate setup. You can leave them all off.

## Public growth study

**No invitation is needed for public audience counts.** With public sizes enabled, Pip looks up only the public group or broadcast channel linked to a current token listing. It checks the public identity before using [Telegram’s member count](https://core.telegram.org/bots/api#getchatmembercount). The study never reads messages, joins, posts or contacts administrators. A separate opt-in reader can still run under the permissions you chose.

Open **Checks → Telegram**. The summary includes current candidates and up to four additional public listings. A reading stays tied to one mint, pool, venue, quote currency, link and chat identity. The study uses temporary memory and restarts when the scanner restarts. A cached count retains its original time. During a scheduled rotation, an idle series can remain in memory for up to 120 seconds without a new reading or a displayed signal. A shared audience, changed identity, missing listing on a requested check or long gap can interrupt the comparison.

- **Measured** needs at least eight distinct readings spanning 10–12 minutes, with observations in both halves. No readings are interpolated.
- **Rising** also needs a starting audience of at least 50, repeated growth in both halves and net growth at a rate of at least five members and 1% per ten minutes. A displayed change is the actual count difference. Spikes and reversals receive separate warnings.
- **Buying confirmed** means fresh market activity for this exact pool met the Volume Flow criteria and included a recent independent sale. A partial **buy activity** label is weaker. Growth and buys do not prove that people joined organically or bought because of Telegram.

These labels are for research only. They cannot affect ranking, satisfy a missing post sample, unlock an X search, add a YES or start a swap. Only verified voluntary contributions or an authorized feed can qualify for a Telegram vote.

## Private setup

Double-click **Connect Social.cmd** in the installed Pip folder. Options **1–6** and **U** work offline. Options **M**, **D**, **7** and **9** contact Telegram. Option **8** contacts Telegram only when stopping Guest Mode. If the environment is missing, open Pip once to prepare it. Use a private screen and turn off recording, screen sharing and clipboard history. Every answer stays hidden, even menu numbers. Press Enter after each answer. An empty answer cancels the current step. **X** closes the menu.

| Choice | What it changes |
| --- | --- |
| 1 | Save a dedicated Telegram bot for public counts only. This replaces saved group and direct access. Stop Guest Mode with **8** first if active. |
| 2 | Enable public Telegram details plus a rolling sample of explicitly submitted commands from authorized public groups. |
| 3 | Save a key for a separate free Weir workspace. Check the current cap under **6** before saving. |
| 4 or 5 | Forget the saved Telegram or Weir settings, respectively. Confirm locally with `REMOVE`. |
| 6 | Choose **0**, **25** or **50** free Weir credits per UTC day for this installation. Confirm with `SAVE`. |
| M | After **1**, type `MEMBER` to enable opt-ins in verified groups that admit the bot as an ordinary member. |
| D | After **M**, type `DIRECT` to add voluntary private submissions. The scanner can poll this dedicated bot even without a group invitation. |
| U | Type `UNDO` to stop direct submissions locally and keep **M**. A group poll can still clear private updates and discard their contents. |
| 7 | After **1**, type `GUEST` for Guest Mode on an eligible bot. Telegram may require a Fragment username. Pip never buys one. |
| 8 | Type `OFF` to stop **M** and **D** locally, or to stop **7** and request that Telegram disable Guest Mode. Public counts remain available. |
| 9 | Check the bot online and display the contributor notice for the saved member, direct or guest profile. Read it before inviting participation. |

For options 1–3, only `SAVE` at the final prompt changes the saved settings. The scanner picks up changes at the next cycle. A saved key only means the protected file exists. For connection checks without X searches, keep **6** at **0**.

**Never provide wallet words, an exchange key, an X login, a phone number or a sign-in code.** Keep tokens out of chat, command arguments, screenshots, logs and web links. Treat the Telegram token as control over that bot. This console has no wallet or trading permissions.

## Telegram

1. Use the official [@BotFather](https://t.me/BotFather) in Telegram to create a **new dedicated bot**. Keep [group privacy](https://core.telegram.org/bots/features#privacy-mode) on. Never use a shared bot, give it admin rights or connect it to personal or business conversations. Use its private inbox only for deliberate submissions if you choose **D**.
2. Choose **1** for public counts only. Use the bot token in the local hidden field. The public reader sends a listed public handle to Telegram for verification and a member count. It does not join, poll messages, read history or post. Missing counts remain unknown.
3. Choose **2** only for public groups you manage with permission and informed participants. The bot must be a member. There must be no webhook or other poller. [Polling](https://core.telegram.org/bots/api#getupdates) can acknowledge the bot’s entire queue, including unrelated updates. Only a dedicated bot is suitable.
4. For option 2, confirm `CONSENT` only after obtaining that permission. Supply one to five distinct **negative numeric group IDs** from the authorized group administrators, separated by commas. Do not use names, invite links or a third-party lookup service. If permission or IDs are uncertain, use option 1 instead.

**Option 2 only** uses the shorter command `/pipshare@YourBot <mint> <comment>`. Replace the placeholders with the bot username, exact Solana mint and a short public comment. Tell participants that submissions can influence automated trades with real money. Submissions are visible to the group. Never include private material. Pip holds the submitted mint, timestamp, forwarding flag and temporary fingerprints of the author, event and wording in memory. It discards unrelated messages.

The same account can send `/pipforget@YourBot` to remove its observations from the active sample. This also excludes same-second submissions. A later original submission can opt back in. Trades, earlier aggregate decisions and Telegram copies may remain. To stop option 2, return to **1** or remove the profile with **4**.

Allow at least ten minutes of uninterrupted coverage for two five-minute windows. A long gap, membership change or incomplete sample can restart collection or withhold a vote. A quiet group, repeated authors or copied wording may leave insufficient evidence.

### Member mode for public token discussions

Choose **M** with the dedicated bot saved under **1**. You do not need numeric group IDs. Keep Telegram privacy enabled, allow the bot to be added to groups and keep Guest Mode off. Use a dedicated bot with an empty queue, no webhook, no other reader, no main web app and no business connection. Setup checks the bot without changing Telegram permissions.

**Checks → Telegram** separates public groups found from groups enrolled. A moderator must welcome the bot into the matching public discussion as an ordinary member without admin rights. Pip never joins, invites, posts, replies or asks people to participate. A listed link is not proof of project ownership or safety.

With **M alone**, Pip checks the [bot's own membership](https://core.telegram.org/bots/api#getchatmember) before [polling](https://core.telegram.org/bots/api#getupdates). Telegram can deliver unrelated updates and private messages. Pip discards those and acknowledges the dedicated queue. If all eligible memberships lapse, group-only polling stops. A lost group, interrupted coverage or changed permissions can invalidate a sample.

Use **9** to display the notice with the actual bot name. Share the notice for your selected mode before anyone contributes. Pip never sends invitations or replies. Each voluntary submission gives permission for that message to influence automated trades with real money. The participant must send a **new standalone message** in the enrolled public group. Replace the bot name, full token address and original comment. A forward, reply or test message is unsuitable.

```text
/pipshare@YourBot I consent to live trading analysis <mint> <original comment>
```

### Direct submissions alongside member mode

Choose **D** only if the bot is dedicated to voluntary submissions. Type `DIRECT` to confirm. Setup checks the bot and queue status online. It leaves pending updates untouched. **From the next scan, polling can acknowledge and clear the entire queue, including private and unrelated updates, even when no group has added the bot.** Previously queued messages cannot establish new consent. Pip discards unrelated content and never fetches chat history.

Use **9** again to display the combined notice. A willing participant can privately send the **same full command shown under member mode** directly to the bot. Never send a wallet key, personal details or credentials. Direct activity reflects submissions to that inbox. It does not establish public group activity.

Only an independently observed live market can start tracking a mint. A message cannot add a token to the scan. A direct sample needs ten uninterrupted minutes of coverage for the same mint and pool, starting after tracking begins. If a verified group is enrolled for that mint, its sample takes priority even while warming up or when the group is quiet. Pip never combines direct and group evidence or picks the stronger score.

Type **U** and then `UNDO` to keep group mode and stop direct contributions. Type **8** and then `OFF` to return to public counts only. The scanner applies changes on the next cycle. Requests in progress may finish. Neither action removes the bot from a group.

### Withdrawing a member or direct submission

Send this standalone command from the same account in an enrolled group. With **D** active, the participant can also send it privately to the bot.

```text
/pipforget@YourBot
```

When processed, the withdrawal removes that account's active contributions from both samples. It also excludes submissions dated in the same second. A later original submission can opt back in. Use the command even if you edited or deleted a post. Telegram may never deliver an edit or deletion. The bot sends no confirmation. A withdrawal cannot reverse a trade, erase previous aggregate decisions or remove Telegram's copies.

Pip discards message text. During collection it holds the mint, timestamp, temporary fingerprints and any applicable public group reference in memory. A temporary withdrawal record blocks delayed copies. If an unread message from a recently lost group could contain a withdrawal, Pip discards the affected coverage without parsing that text. If withdrawal tracking fills up, scoring pauses until the affected period has passed.

### Guest Mode for public token discussions

This separate option works only if Telegram accepts activation. A Fragment username rejection leaves a counts-only profile unchanged. The commands above are for member and direct modes. The mentions below apply only to Guest Mode.

Pip looks at public Telegram links listed for the exact Solana tokens it scans. It checks [group metadata](https://core.telegram.org/bots/api#getchat) and follows a channel's public discussion link only when the group links back. It checks each candidate again before scoring it. These links identify a listed discussion. Anyone can promote an inaccurate listing. Pip cannot certify the project's legitimacy or the identity of the people behind the accounts.

With [Guest Mode](https://core.telegram.org/api/bots/guest-mode), people can address the bot without adding it to the group. This setting applies to the entire bot. Mentions can come from other conversations, including private chats. Use a separate bot with privacy mode on and no webhook, Mini App, business connection or other poller. Pip requests guest updates only. Polling can acknowledge earlier unrelated updates. Pip discards private and unrelated messages without scoring, forwarding or storing the content. It never sends a reply, joins a group or reads chat history.

**No contributions means no YES.** The people in a group must know the bot and deliberately contribute. Keep to the community's rules, share the notice before asking for participation and respect [Telegram's data rules](https://telegram.org/tos/bot-developers#4-3-data-scraping). Never solicit coordinated endorsements or send duplicate test posts to a live bot.

#### Participation notice

An opt-in can influence real automated trades. Pip counts recent activity for the exact token and checks for repeated accounts or wording. It temporarily holds a timestamp, group reference, token address and keyed fingerprints of the author, event and wording in memory. It drops the original text. Aggregate votes and market decisions remain in the local history. Telegram and the public discussion may retain the original post. Never include confidential information.

For a contribution, use the bot's actual public name from **9**. Each willing participant may start a new, standalone public message in a matching group with their own original words. Replace both placeholders. The token mint must be the complete Solana token address.

```text
@YourBot PIPSHARE I consent to live trading analysis <mint> <original comment>
```

To withdraw, the same contributor can address the bot again in the public group. When processed, this removes active contributions and excludes submissions dated in the same second. A later original submission can opt back in. The command cannot undo a trade or remove earlier aggregate decisions. Editing or deleting a Telegram post may produce no update, so use this explicit command.

```text
@YourBot PIPFORGET
```

Data gaps, changed group identities, missed updates, expired evidence and a restart can reset the sample. Option **8** stops local guest collection at the next scan. If Telegram cannot confirm the remote change, check Guest Mode in [BotFather](https://t.me/BotFather). Disable Guest Mode before choosing options 1, 2 or 4 again. No social setting authorizes swaps.

### What can earn a Telegram vote

**Checks → Telegram** shows stream health separately from public audience sizes and accepted submissions. Totals can span multiple tokens. An accepted submission alone cannot earn a YES. Each mint needs its own ten-minute sample. The two five-minute windows each need at least five usable messages from at least three accounts. The latest window needs at least ten distinct accounts with original wording, at least 25% growth, at most 25% suspected repetition and a fresh original within two minutes. The accounts may belong to fewer people.

Pip excludes forwards and every occurrence of repeated wording from qualifying activity and freshness. It also excludes matching normalized wording found in a completed X sample. Previous authors with actual wording remain in the growth baseline, and suspicious current messages still contribute to the risk estimate. Eight prior authors and ten current original authors give exactly 25% growth. A public headcount cannot replace any of these checks.

## Weir

[Weir](https://weirapp.io) is an independent service **unlicensed by X**. Coverage can be incomplete, delayed or unavailable. Enable it only if you have permission to use the data and accept the provider’s terms.

- Use a dedicated personal workspace with only the free grant, no payment card, billing, prepaid packs, referrals or other users. **Never add funds.** Both test and live keys consume credits.
- Choose **3** only with a key restricted to `read:x`. The `FREE` prompt is your confirmation of eligibility and scope. If you cannot verify those conditions, leave it off.
- Before each search the reader checks [usage](https://docs.weirapp.io/reference/account/getUsage) and rejects paid, mixed, ambiguous or insufficient balances. The check and search are separate requests. A change in between could affect billing. Review [Weir’s billing rules](https://docs.weirapp.io/billing) before enabling.
- Pip uses an [exact mint query](https://docs.weirapp.io/reference/x/searchX), excludes replies, reposts and quotes, and checks for duplicates locally. The ten-minute sample ends 15 seconds before collection. A deciding search normally uses up to two pages of 20 posts or fewer. A third page can finish a promising sample if the two receipts are verified, the sample could qualify and there is room for the full third page of 20 plus its request. The [last cursor must be explicitly null](https://docs.weirapp.io/pagination). Missing or incomplete pages cannot earn a YES.

A funded scan requires a fresh verified route and both risk approvals. Nine qualifying votes outside social get priority. Eight can qualify for a deciding search when the Telegram sample meets the required author, growth, freshness and repetition checks. Comparing the two sources can still reveal copies. A delayed balance in a funded session saves the slot.

With **50** credits and no deciding candidate, an idle authorized wallet may research a qualifying eight. Pip prefers direct USDC or the top size. A verified deep PumpSwap SOL pool can also qualify with volume, migration, calm markets and at least one large buyer with $250 in net buying across the sample. It still needs an entry signal, fresh two-way pricing and both risk approvals. Weir uses the mint. A missing X profile is fine. A malformed one still blocks the early search.

The first early search reserves up to three pages of nine posts each, at most 30 free credits in total. If each previous early search stopped at one verified page and the day's total cost is only 1 to 3 credits, another can use three pages of eight. This mechanism can start at most four early searches, separated by the normal cooldown. A prior unconfirmed debit or deciding search prevents more early searches. At least 20 of the 50 credits remain available for a deciding search, subject to usage elsewhere and the provider balance. Every page needs a fresh free-only check and a matching receipt. All pages normally share 8.4 seconds. If the funded scanner is idle, it can use up to 18 seconds of spare time inside the scan. The free credit limits still apply. The server can require a longer wait across restarts. The **25** setting permits only deciding searches in a funded scan.

The same process can compare one complete sample again for up to 75 seconds with its original post times, a fresh market review and a new Telegram check. It keeps temporary fingerprints and aggregate classifications in memory. A nine including a new X YES from this early check can receive one follow-up on the same active pool. No account, price, social vote or risk decision is reused. All twelve workers vote before a signal can pass.

For **D** participants, **9** in Connect Social shows the contribution notice. After verifying the configured bot, the private guide can show up to three recent public mint addresses from the last scan. Never send money to a token mint. An address appearing there conveys no recommendation. The dashboard shows accounts before the copy checks. A visible count alone cannot qualify a post or a vote.

The **X selection** summary counts eligible candidates before choosing one sample. It also shows the number of complete routes without a veto and the best score among the ten other voters. These counts can refer to different tokens. A later quote expiry can change the final ballot. When a first page already rules out a qualifying sample even if all remaining pages were ideal, Pip can stop early. It can request another page for Telegram copy checks if the remaining quota and coverage checks allow. Repeated wording cannot provide newer independent evidence for X. A cooldown remains visible even when a different token is reviewed.

### Free credit limits

**Choice 6** controls automatic Weir searches. **0** pauses them and is the default. **25** or **50** sets the maximum number of free credits for one UTC day. The reader reserves one credit per page plus one per post. A fresh sample needs space for at least five earlier posts and ten current originals. For a deciding search, two equal page reservations need at least **18 credits** of remaining room. This minimum does not guarantee that the search will be complete. A separately enabled direct X API has its own limits and can cost money.

Pip spaces samples **at least 30 minutes apart**. It can wait much longer because it spreads the remaining allowance over the rest of the day and the provider’s grant period. A search may never run if coverage, quota or route checks fail. A daily reset at midnight UTC does not end an existing cooldown. On **Checks**, see **Social connections** for the last account check and credits used or reserved today. The local counter shows the earliest next search time in UTC while a delay is active. This is a lower bound. The scanner must also find an eligible token with a verified quote.

The cap, usage and cooldown survive restarts of the same installation. Pip reserves each page’s maximum cost before requesting it. An uncertain response leaves the reservation counted. Lowering a cap or replacing a key does not erase usage. Other installations and apps do not share this local limit. Keep the workspace dedicated to this installation.

## Check connections and votes

- **Check Social.cmd** makes live, read-only checks for configured services. It verifies Telegram bot identity and checks Weir permissions and free usage. It requests no posts, Telegram updates or trades. Its output reports status without showing keys, group IDs or post text. A zero Weir cap still allows these connection checks.
- Open **Checks** on Pip’s dashboard and select **X** or **Telegram**. The scanner can reuse a connection result for ten minutes. Compare **X connection** and **X allowance** or **Channel sizes** and **Telegram stream** with the latest token’s coverage. A verified bot does not establish permission or activity in any group.
- **X Sentiment** and **TG Scanner** vote separately. Each needs fresh original wording and two active five-minute windows for the same mint. A working connection can still produce a NO because of sparse activity, copied wording, stale data or an incomplete sample. **No X comparison** means overlap with X is unknown. Telegram can still qualify on its own. Separate votes cannot prove the people behind the accounts are independent.

## Disconnect and troubleshoot

The console protects separate files under `%LOCALAPPDATA%\PipMarketLabSocial` using the current Windows user’s DPAPI protection. Programs with access as that user can still read them. No encrypted file is needed in the project, shared folder or wallet directory.

**4** removes the saved Telegram profile. Stop Guest Mode with **8** first if active. **5** forgets Weir. Set **6** to **0** as well to keep future Weir searches paused. Requests already in progress may finish. Revoke the key at its provider to end provider access. Manual settings survive local removal.

An explicit nonempty provider setting in `.env`, including `false`, takes precedence over the corresponding console profile. An active Telegram export blocks the saved Telegram profile. An active X export or direct X reader blocks the saved Weir profile. Leave overrides blank when using the console. Restart the public scanner after editing `.env`. The console itself never edits that file.
