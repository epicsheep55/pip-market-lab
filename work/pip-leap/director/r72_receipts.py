from recover_receipts import reconcile
FILES={
  "signals": "r72-73.json",
  "creatives": "r72-73.json",
  "engineering": "r72-73.json",
  "critics": "r72-73.json",
  "execution": "r72-73.json",
  "research": "r72-73.json",
  "product": "r72-73.json",
  "edge": "r72-73.json"
}
TIMES={
  "signals": [
    "2026-12-27T02:05:25Z",
    "2026-12-27T02:09:44Z"
  ],
  "creatives": [
    "2026-12-27T02:05:00Z",
    "2026-12-27T02:10:37Z"
  ],
  "engineering": [
    "2026-12-27T02:04:54Z",
    "2026-12-27T02:11:12Z"
  ],
  "critics": [
    "2026-12-27T02:05:15Z",
    "2026-12-27T02:11:21Z"
  ],
  "execution": [
    "2026-12-27T02:05:07Z",
    "2026-12-27T02:11:21Z"
  ],
  "research": [
    "2026-12-27T02:05:58Z",
    "2026-12-27T02:11:21Z"
  ],
  "product": [
    "2026-12-27T02:07:29Z",
    "2026-12-27T02:13:13Z"
  ],
  "edge": [
    "2026-12-27T02:05:30Z",
    "2026-12-27T02:11:43Z"
  ]
}
NOTE="Distinct synthetic and retrospective accounting tests, hard counterexamples, evidence requirements and publication checks. No new market data. A receipt time is either the lead handoff or the first direct file verification."
if __name__=="__main__":
    reconcile(72,FILES,TIMES,"handoff-r72-73.json",NOTE)
