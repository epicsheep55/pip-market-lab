from recover_receipts import reconcile
FILES={
  "engineering": "r112-113.json",
  "execution": "r112-113.json",
  "signals": "r112-113.json",
  "edge": "r112-113.json"
}
TIMES={
  "engineering": [
    "2026-12-27T04:52:04Z",
    "2026-12-27T05:10:47Z"
  ],
  "execution": [
    "2026-12-27T04:51:45Z",
    "2026-12-27T14:32:29Z"
  ],
  "signals": [
    "2026-12-27T04:51:59Z",
    "2026-12-27T14:34:55Z"
  ],
  "edge": [
    "2026-12-27T04:51:55Z",
    "2026-12-27T14:35:40Z"
  ]
}
NOTE="Four continuing groups and three engineering reviewers studied a synthetic constant-product calculation, spending constraints and their limitations. The three engineering reviewers and the two groups focusing on signals and execution finished their stages to conserve resources. No real quote availability was assumed. Research retained only paired summaries, excluded from the stage totals. The other leads' post-interruption filings are recorded at their actual receipt times."
if __name__=="__main__":
    reconcile(112,FILES,TIMES,"handoff-r112-113.json",NOTE)
