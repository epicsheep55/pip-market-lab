from recover_receipts import reconcile
FILES={
  "signals": "r108-109.json",
  "execution": "r108-109.json",
  "edge": "r108-109.json"
}
TIMES={
  "signals": [
    "2026-12-27T04:41:48Z",
    "2026-12-27T05:29:48Z"
  ],
  "execution": [
    "2026-12-27T04:42:04Z",
    "2026-12-27T05:32:35Z"
  ],
  "edge": [
    "2026-12-27T04:41:58Z",
    "2026-12-27T05:33:54Z"
  ]
}
NOTE="Four active teams reviewed identification of repeated evidence, conditional role association, equal-mint sensitivity and consistent route prices using published aggregates and analytic constructions. No new studies or observations were performed by these reviewers. Research retained only paired summaries, excluded from the stage totals. The other leads' post-interruption filings are recorded at their actual receipt times."
if __name__=="__main__":
    reconcile(108,FILES,TIMES,"handoff-r108-109.json",NOTE)
