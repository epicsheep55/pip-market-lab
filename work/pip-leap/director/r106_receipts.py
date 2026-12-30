from recover_receipts import reconcile
FILES={
  "signals": "r106-107.json",
  "execution": "r106-107.json",
  "edge": "r106-107.json",
  "research": "r106-107.json"
}
TIMES={
  "signals": [
    "2026-12-27T04:37:24Z",
    "2026-12-27T05:27:12Z"
  ],
  "execution": [
    "2026-12-27T04:34:32Z",
    "2026-12-27T05:27:52Z"
  ],
  "edge": [
    "2026-12-27T04:37:19Z",
    "2026-12-27T05:28:23Z"
  ],
  "research": [
    "2026-12-27T04:37:15Z",
    "2026-12-27T05:28:59Z"
  ]
}
NOTE="Four active teams reviewed the Readiness support, positive mark sensitivity and counterfactual costs. Execution began with the separate evidence study design before its peer review on supplemental aggregates. Price illustrations are conditional, and the remaining sixty specialists stayed closed."
if __name__=="__main__":
    reconcile(106,FILES,TIMES,"handoff-r106-107.json",NOTE)
