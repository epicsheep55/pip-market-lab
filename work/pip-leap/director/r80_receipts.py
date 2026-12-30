from recover_receipts import reconcile
FILES={
  "research": "r80-81.json",
  "product": "r80-81.json",
  "engineering": "r80-81.json",
  "execution": "r80-81.json",
  "signals": "r80-81.json",
  "creatives": "r80-81.json",
  "edge": "r80-81.json",
  "critics": "r80-81.json"
}
TIMES={
  "research": [
    "2026-12-27T02:27:47Z",
    "2026-12-27T02:31:06Z"
  ],
  "product": [
    "2026-12-27T02:28:11Z",
    "2026-12-27T02:33:07Z"
  ],
  "engineering": [
    "2026-12-27T02:28:15Z",
    "2026-12-27T02:38:42Z"
  ],
  "execution": [
    "2026-12-27T02:28:00Z",
    "2026-12-27T02:39:08Z"
  ],
  "signals": [
    "2026-12-27T02:27:51Z",
    "2026-12-27T02:39:25Z"
  ],
  "creatives": [
    "2026-12-27T02:27:55Z",
    "2026-12-27T02:39:22Z"
  ],
  "edge": [
    "2026-12-27T02:27:42Z",
    "2026-12-27T02:43:05Z"
  ],
  "critics": [
    "2026-12-27T02:28:05Z",
    "2026-12-27T02:43:50Z"
  ]
}
NOTE="Independent feasibility, measurement and missing-evidence challenges before the duration case study. Counts identify reported tasks and peer reviews, not independent predictions or fills."
if __name__=="__main__":
    reconcile(80,FILES,TIMES,"handoff-r80-81.json",NOTE)
