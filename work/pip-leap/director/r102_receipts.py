from recover_receipts import reconcile
FILES={
  "critics": "r102-103.json",
  "engineering": "r102-103.json",
  "product": "r102-103.json",
  "creatives": "r102-103.json",
  "signals": "r102-103.json",
  "execution": "r102-103.json",
  "edge": "r102-103.json",
  "research": "r102-103.json"
}
TIMES={
  "critics": [
    "2026-12-27T04:24:45Z",
    "2026-12-27T04:35:00Z"
  ],
  "engineering": [
    "2026-12-27T04:24:36Z",
    "2026-12-27T04:53:22Z"
  ],
  "product": [
    "2026-12-27T04:25:16Z",
    "2026-12-27T04:53:56Z"
  ],
  "creatives": [
    "2026-12-27T04:25:12Z",
    "2026-12-27T04:54:38Z"
  ],
  "signals": [
    "2026-12-27T04:25:08Z",
    "2026-12-27T05:15:46Z"
  ],
  "execution": [
    "2026-12-27T04:24:41Z",
    "2026-12-27T05:16:33Z"
  ],
  "edge": [
    "2026-12-27T04:25:04Z",
    "2026-12-27T05:17:30Z"
  ],
  "research": [
    "2026-12-27T04:25:20Z",
    "2026-12-27T05:18:03Z"
  ]
}
NOTE="All original specialists submitted the first review. During low-memory triage, Engineering and Critics finished, then Product and Creatives finished. Critics preserved three peer reviews and twelve peer gaps. The separate library reviewer contributed editorial work only. No count is a simultaneous headcount."
if __name__=="__main__":
    reconcile(102,FILES,TIMES,"handoff-r102-103.json",NOTE)
