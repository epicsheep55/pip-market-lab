# Pip research index

This is the research archive behind Pip. Start with [five offline experiments](../docs/RESEARCH.md) or the [small research package](../outputs/Pip-Research-Lab/research/). For the maintained application, see [the Python app](../outputs/crypto_consensus/). The [AI development workflow](../docs/AI_WORKFLOW.md) explains how implementation and independent review were separated.

## A guided tour

| Question | First file to inspect | What to look for |
| --- | --- | --- |
| Can a signal depend on an observation that arrives too late? | [Signal test](pip-lab-v1/live33/ideas/next/residual/test_signal.py) | Conditions on completed bars, missing values and ties |
| Can two quotes belong to one decision? | [Quote timing](pip-lab-v1/progress50/execution/round27/quote_guard/rule.py) | Order, expiry and boundary timestamps |
| How much cost can a small position absorb? | [Fee room](pip-lab-v1/progress50/execution/round25/fee_room/rule.py) | Integer rounding and price impact |
| Can a vote count with missing launch evidence? | [Migration validation](pip-lab-v1/progress50/execution/round25/stop_gap/rule.py) | Identity, pool match and the lifetime of the evidence |
| How would you choose a defensive group of equities? | [Sector study](pip-lab-v1/pulse33/ideas/simulate.py) | Selection using only past joint declines |
| How do you avoid counting the same company twice? | [News and issuer accounting](pip-lab-v1/sprint50/news/cash/projection.py) | Issuer grouping and the difference between invested and total capital |
| How are prices in another currency handled? | [International portfolio study](pip-lab-v1/pulse33/validation/portfolio/simulate.py) | Dated selection and local-currency marks |
| What qualifies as evidence of progress? | [Fictional evidence checks](pip-lab-v1/progress50/evidence/round59/test_state.py) | Missing inputs, incomplete comparisons and rejection of unsupported credit |

## Original development paths

- [pip-lab-v1](pip-lab-v1/) includes [thematic research](pip-lab-v1/teams/), [validation rounds](pip-lab-v1/progress50/), [execution research](pip-lab-v1/live33/), [equities and news](pip-lab-v1/pulse33/), [international market studies](pip-lab-v1/world33/) and [cross-checks](pip-lab-v1/sprint50/).
- [pip-leap](pip-leap/) groups prototype architectures, signal experiments, execution studies and independent reviews.
- [pip-eight-evidence](pip-eight-evidence/) investigates the effects of fees, size, market quality and incomplete evidence on small-position simulations.
- [pip-strategy-lab](pip-strategy-lab/), [pip-next-lab](pip-next-lab/) and [pip-forward-lab](pip-forward-lab/) contain earlier strategy comparisons and forward-study tooling.

The original directory names identify development rounds. They do not count active workers. A file under `live33` can be a fictional test or a historical reader. Only the [application](../outputs/crypto_consensus/) defines the current runtime roles.

## Reproducibility limits

This is a **source archive**. Separate experiments can use incompatible schemas, optional packages or the same filename for different hypotheses. Some scripts reference old relative paths, stored input hashes, study manifests or data supplied under separate access terms. Inputs with private information, unsettled provenance or redistribution restrictions are excluded. Archived readers may contact providers or write files if run. Avoid running the archive wholesale.

Use the listed offline examples to evaluate executable behavior. The [portable replay](../replay/) deliberately supplies synthetic prices and fees to make the accounting repeatable. The [release notes](../docs/RELEASE.md) describe how the public tree differs from the development environment.
