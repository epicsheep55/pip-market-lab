# Public release boundaries

Pip Market Lab is a source release for technical review. The application keeps the original package layout so that its imports, tests and static web assets stay together. The demos run locally with fictional inputs.

## What changed for publication

- The Python CLI now defaults to the standard-library tutorial. The Windows launch shortcut opens the static walkthrough.
- The shared Markets renderer accepts an explicit offline example on the [walkthrough page](../demo/markets.html). It uses a fixed time and fictional data there. It skips network polling and wallet redirects, including when the example cannot load. The public monitor keeps its normal data path.
- The public CLI refuses wallet creation, recovery, balance access and swap authorization. The four-step mock simulation and public monitor remain separate. The transaction and signing modules remain available for engineering inspection. They have no independent security certification.
- Application and social data paths use a dedicated namespace. The sample environment contains blank optional settings. No setup, login or personal data is required to try either demo.
- Example balances, mint identifiers and social test identities were reviewed and replaced with fictional fixtures where necessary. The repository contains public protocol constants and test vectors. Do not use test vectors as credentials.
- The source tree excludes private configuration, account records, local paths to user data, wallet backups, authentication material, trading logs, raw third-party datasets, provider replies, browser profiles and local evidence archives. Generated builds, virtual environments, dependency caches and duplicate installation copies stay outside the repository.

## What runs independently

| Component | Inputs and scope |
| --- | --- |
| [Browser walkthrough](../demo/) | Four scripted ballots and a controllable quote age. No network. |
| [Markets walkthrough](../demo/markets.html) | 31 fictional assets with filters, team summaries and a cost comparison. Requires the full download. |
| [Command-line tutorial](../demo.py) | Supplied findings passed to the Python voting engine. |
| [Application](../outputs/crypto_consensus/) | Four synthetic cycles by explicit demo command. The optional monitor uses network feeds. |
| [Portfolio replay](../replay/) | Two synthetic cases with costs and a best-round omission. |
| [Research package](../outputs/Pip-Research-Lab/research/) | Portable calculations with anonymous inputs and a replacement for the workstation-specific sampler. |
| [Research archive](../work/) | Original study code and tests. Only the [specified subset](RESEARCH.md) has a self-contained recipe here. |

The research inventory includes 7,550 reviewed files across the archive and lab. It omits 462 candidate source files with unresolved privacy or redistribution questions. The app, walkthroughs, portable examples and their tests are provided separately from those omitted inputs.

The repository starts from a curated snapshot. Commit history begins with publication, so it cannot reconstruct private work sessions, intermediate installations or historical data. The standalone lab uses injected functions and new fictional fixtures where the original installation needed local services. Raw market histories, broker exports, private task boards and third-party source packages have not been distributed.

## Attribution

The project is an original, AI-assisted implementation. The role structure and the fictional ballot exercise draw on the FLIP12 walkthrough by @gobi_automates, [a public comparison](https://x.com/rugikkk/status/2125600749736411502), [RGK’s description](https://x.com/rgk_degen/status/2129535724789629262) and the [SebAI guide](https://www.scribd.com/document/1106971580/SebAI-Grok-AI-Trading-Bot-Guide). Their private source, transactions and reported returns have not been independently verified. Third-party videos, guides and trading histories are excluded.

Manrope is distributed with its [font license](../demo/manrope-LICENSE.txt). The [dashboard copy](../outputs/crypto_consensus/dashboard/web/manrope-LICENSE.txt) carries the same notice. Python dependencies are installed from the [requirements file](../outputs/crypto_consensus/requirements.txt). The applications and source repositories cited in design notes have their own terms.

## Responsible use

Use the synthetic workflows in the [project guide](../README.md) for demonstrations. Avoid committing runtime output, credentials or provider data. If you find a bug, share a minimal fictional input that reproduces it. Never post keys, account identifiers, trading records or recovery material in an issue.
