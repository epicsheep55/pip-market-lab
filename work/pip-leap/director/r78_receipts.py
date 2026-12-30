from recover_receipts import reconcile
FILES={
  "signals": "r78-79.json",
  "critics": "r78-79.json",
  "research": "r78-79.json",
  "edge": "r78-79.json",
  "creatives": "r78-79.json",
  "execution": "r78-79.json",
  "product": "r78-79.json",
  "engineering": "r78-79.json"
}
TIMES={
  "signals": [
    "2026-12-27T02:23:04Z",
    "2026-12-27T02:25:45Z"
  ],
  "critics": [
    "2026-12-27T02:22:22Z",
    "2026-12-27T02:26:21Z"
  ],
  "research": [
    "2026-12-27T02:22:54Z",
    "2026-12-27T02:26:45Z"
  ],
  "edge": [
    "2026-12-27T02:22:16Z",
    "2026-12-27T02:27:20Z"
  ],
  "creatives": [
    "2026-12-27T02:22:59Z",
    "2026-12-27T02:27:23Z"
  ],
  "execution": [
    "2026-12-27T02:22:48Z",
    "2026-12-27T02:28:46Z"
  ],
  "product": [
    "2026-12-27T02:23:08Z",
    "2026-12-27T02:29:03Z"
  ],
  "engineering": [
    "2026-12-27T02:22:43Z",
    "2026-12-27T02:31:10Z"
  ]
}
NOTE="Direct and wrapped path feasibility proofs with synthetic adversarial tests. Same 119 specialists. Search only asks whether a strict positive modeled amount exists. No amount is recommended or selected. The actual observations remain sealed for this research until final release."
if __name__=="__main__":
    reconcile(78,FILES,TIMES,"handoff-r78-79.json",NOTE)
