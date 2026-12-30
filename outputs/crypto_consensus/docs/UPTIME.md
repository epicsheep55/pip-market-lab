> **Design archive.** This describes the original desktop application. The [public build](../../../README.md) starts offline and blocks wallet access through its CLI. Configurations, historical counts and optional provider requirements may differ. Do not enter credentials for the demo.

# Keep Pip scanning

[Quick start](../README.md) · [Wallet](WALLET.md) · [Codex](CODEX.md) · [Operating guide](OPERATIONS.md)

Pip runs on the computer where you open it. Closing a browser tab leaves the scanner running. It needs an awake computer, an active user session, internet access and working market data. Closing the Codex chat does not provide cloud hosting. Keep your computer locked when unattended. Do not disable Windows security, automatic updates or login protection for a bot.

The live scanner targets **30 seconds between scan starts**. The countdown uses the end of the previous scan and time already spent gathering data. Reviews never overlap. A slow scan leaves at least five seconds before the next one. Empty batches wait the full interval. After a trade approval, Pip keeps that batch available for at least the full 30-second wallet check window. This does not extend the lifetime of an approval, price or route. Network delays, rate limits and outages can slow the scanner. The wallet checks open positions separately.

## What recovers on its own

| Event | Response |
| --- | --- |
| A voter stops responding | The pool replaces it. A current heartbeat and an actual vote are separate checks. A fault prevents entry and can disarm the signer. |
| The scanner crashes or stalls | The supervisor requests a disarm and restarts the scanner. The replacement uses a new generation of evidence. |
| The supervisor crashes or misses heartbeats | The guardian keeps the dashboard available and rebuilds the watch-only tree. Backoff limits repeated restarts. |
| The host sleeps and resumes | No checks or exits run during sleep. If the original processes survive, the guardian detects a significant gap, requests a disarm and starts a new monitoring generation. Check the wallet separately. |
| A service is rate-limited | The app waits for the provider and keeps missing data unknown. The one-minute default leaves room for network requests. Try the Checks tab before restarting. |
| The whole app exits, the PC shuts down or the Windows user signs out | A new session must start the scanner. No wallet authority survives a restart. |
| You stop Pip manually | A persistent STOP file prevents automatic resumption. Use **Open Pip.cmd** to opt back in. The wallet still needs independent authorization. |

## After signing back into Windows

Open **Resume Scanner.cmd**. It starts only public monitoring with an existing installation. It respects an earlier manual stop. **Open Pip.cmd** explicitly starts monitoring and opens the browser.

If you want monitoring to start whenever you sign in, Windows supports a per-user Startup folder. After testing the launcher once, press **Win + R**, type `shell:startup` and put a **shortcut** to **Resume Scanner.cmd** there. Keep the original launcher with the app. Remove the shortcut to turn this off. Never put a wallet launcher or secret in Startup. See [Microsoft’s startup guide](https://support.microsoft.com/en-us/windows/experience/startup-boot/configure-startup-applications-in-windows).

This release does not install a startup task, Windows service, scheduled job, power override, remote host or background signer. For monitoring through a PC shutdown, use a separately maintained always-on host. Keep the wallet, signing key, browser dashboard and local financial records off any untrusted host. A remote scanner cannot authorize this computer’s signer.

## Verify the running scanner

1. Open **Checks**. The guardian should be monitoring. Wait for a full round. Ensure the twelve current processes have each voted.
2. Open **Agents**. Confirm twelve distinct process IDs and recent pulses. Votes are independent rule evaluations and can disagree. Review NO reasons in **History**.
3. Check the last scan and evidence coverage. A live process can still have no comparable data. An unavailable creator record or an inactive social source never gets a default YES.
4. Run **Check Health.cmd**. It reads the local files. A current guardian, linked supervisor, live scanner run and twelve current votes are required for a healthy report. A healthy report cannot establish wallet or market safety.
5. For diagnosis, use `runtime/mainnet/guardian_events.jsonl`, `progress.jsonl`, `voter_events.jsonl` and any `worker_errors.jsonl`. These are local operational records. They do not create alerts on a phone or in an inactive chat.

## Wallet sessions

Only the separate foreground wallet session checks and submits actual exits. It cannot guarantee an exit at a given price. Keep the screen private, retain offline recovery and check that you can control the wallet independently. If an outage occurs, **check the wallet and any pending transaction before considering another session**. A stop signal prevents subsequent submissions when observed. It cannot cancel one already sent and it does not close open positions.
