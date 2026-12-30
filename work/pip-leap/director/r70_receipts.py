from recover_receipts import reconcile
FILES={
  "execution": "r70-71.json",
  "signals": "r70-71-combined.json",
  "creatives": "r70-71.json",
  "research": "r70-71.json",
  "edge": "r70-71.json",
  "engineering": "r70-71.json",
  "critics": "r70-71.json",
  "product": "r70-71.json"
}
TIMES={
  "execution": [
    "2026-12-27T01:52:40Z",
    "2026-12-27T02:05:07Z"
  ],
  "signals": [
    "2026-12-27T01:53:05Z",
    "2026-12-27T02:09:44Z"
  ],
  "creatives": [
    "2026-12-27T01:53:20Z",
    "2026-12-27T02:08:41Z"
  ],
  "research": [
    "2026-12-27T01:53:12Z",
    "2026-12-27T02:09:07Z"
  ],
  "edge": [
    "2026-12-27T01:52:55Z",
    "2026-12-27T02:11:21Z"
  ],
  "engineering": [
    "2026-12-27T01:52:33Z",
    "2026-12-27T02:11:21Z"
  ],
  "critics": [
    "2026-12-27T01:52:47Z",
    "2026-12-27T02:11:21Z"
  ],
  "product": [
    "2026-12-27T01:53:28Z",
    "2026-12-27T02:13:13Z"
  ]
}
NOTE="Original named sessions restored serially across desks. First replies and peer checks on released public summaries, economic assumptions and synthetic cases. Source receipts reflect leader delivery or direct file verification. Reopening a session earns no extra receipt."
if __name__=="__main__":
    reconcile(70,FILES,TIMES,"handoff-r70-71.json",NOTE)
