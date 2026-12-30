# How to judge whether Pip earns anything

The question is whether repeatable, realized gains exceed losses, network charges, operating expenses and the value of the time involved. More votes or more swaps alone cannot establish this.

## Read the wallet first

- The balance covers the assets tracked in the separate wallet. USDC and SOL can change value in dollars between checks. When there have been no swaps, no external debits and no open positions, the change reflects those prices.
- The headline shows the last available balance if the wallet connection expires. Unconfirmed orders stay pending. Only a reconciled final receipt is a fill. Check **History → Confirmed fills** and the [receipt ledger](LEDGER.md).
- Include any failed transaction fees and unrecovered account deposits. Track deposits and withdrawals separately from trading results. Do not count the same network fee or pool fee twice. Include the costs of feeds, computing and time. Compare the result with keeping the same starting USDC and SOL over the same period. Treat a token without a viable sale route as unresolved risk.
- Every worker implements one set of rules. Several workers use the same quote or risk data. Their agreement is neither independent statistical evidence nor a probability of winning.

## What the scanner can show

**Recent reviews** covers up to 180 completed or attempted live token reviews in this scanner process, including repeats and watch-only reviews. The same mint in the same scan is counted once. Vote totals and source overlaps use complete, consistent ballots only. A two-way quote is indicative. An approval still needs fresh wallet checks.

**What happened next?** measures an observation after a decision, including rejected decisions. It starts once per mint, at the first complete live review with an affirmative size vote, both risk votes and a valid two-way quote for that size. It retains up to 512 different mints in memory. It uses prices from the scanner’s existing requests and has no role in the vote. The study and recent counts reset when the scanner restarts or its diagnostic state has to be discarded.

| Field | Interpretation |
| --- | --- |
| Median immediate gap | The difference between the quoted USDC input and minimum immediate resale output, divided by input. A positive number means the exit quote is lower. This already includes slippage allowances. Network fees, account deposits and future price moves remain unknown. |
| 5 and 15 minutes | Change from the price used for the original review to the first fresh price for the exact mint, pool, venue and quote asset. Both the source timestamp and the scanner observation must fall within the minute starting five or fifteen minutes after the decision. The original mark may precede the decision by up to 120 seconds. |
| Due | Observation windows that have closed after six or sixteen minutes, respectively. Pending windows are excluded. |
| Matched and higher | The number with usable same-pool data and how many of those prices rose. Missing prices stay unknown. The median price move uses matched observations only. |

A first-price conflict leaves that observation unknown. Quotes can be missing precisely because liquidity vanished. These samples favor markets that remain visible. Neither a later mark nor an initial reverse quote tells you the price you could actually receive. These indicators are unsuitable for calculating win rates or net returns.

The optional offline command in [Operations](OPERATIONS.md#checking-performance-without-orders) reads the existing decisions journal. It can compare earlier rejections with later **recorded reviews** only. It has no access to the broader in-memory price stream. Keep its denominator, dates and eligibility criteria separate.

## A practical go or stop test

1. Decide on a time and cost budget in advance. Keep the decision thresholds fixed over the observation period. Record provider outages, open inventory, quote gaps and potential exits that could not be verified.
2. Compare results against both unchanged holdings and a simpler workflow. Report the number of distinct tokens and full entry-to-exit outcomes. Recalculate without the best trade and with conservative exit costs. Single windfalls and incomplete prices do not establish an advantage.
3. If opportunities fail before execution, the system has no demonstrated return. If net results rely on one outlier, missing sales, unpriced time or extra deposits, treat the result as inconclusive. Stop paying for data and reassess before risking additional funds.

**The 10/12 rule and both vetoes remain mandatory.** A 15% hard stop is an attempted exit. Actual losses may be greater. The net balance profile has no wallet-wide loss pause. A disconnected, stopped or sleeping computer cannot keep your exit session active.
