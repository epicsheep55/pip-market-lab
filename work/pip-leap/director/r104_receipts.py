from recover_receipts import reconcile
FILES={
  "signals": "r104-105.json",
  "execution": "r104-105.json",
  "edge": "r104-105.json",
  "research": "r104-105.json"
}
TIMES={
  "signals": [
    "2026-12-27T04:33:15Z",
    "2026-12-27T05:19:28Z"
  ],
  "execution": [
    "2026-12-27T04:33:19Z",
    "2026-12-27T05:20:05Z"
  ],
  "edge": [
    "2026-12-27T04:33:25Z",
    "2026-12-27T05:21:01Z"
  ],
  "research": [
    "2026-12-27T04:33:30Z",
    "2026-12-27T05:26:31Z"
  ]
}
NOTE="Four teams retained active specialists. Engineering and Critics contributed lead-level checks excluded from the specialist totals. The other four groups of fifteen remained closed to conserve memory. The counts include only written, individually attributed work."
if __name__=="__main__":
    reconcile(104,FILES,TIMES,"handoff-r104-105.json",NOTE)
