from recover_receipts import reconcile
FILES={
  "research": "r90-91.json",
  "product": "r90-91.json",
  "edge": "r90-91.json",
  "engineering": "r90-91.json",
  "signals": "r90-91.json",
  "creatives": "r90-91.json",
  "execution": "r90-91.json",
  "critics": "r90-91.json"
}
TIMES={
  "research": [
    "2026-12-27T03:21:38Z",
    "2026-12-27T03:27:42Z"
  ],
  "product": [
    "2026-12-27T03:20:27Z",
    "2026-12-27T03:28:54Z"
  ],
  "edge": [
    "2026-12-27T03:19:42Z",
    "2026-12-27T03:28:49Z"
  ],
  "engineering": [
    "2026-12-27T03:25:15Z",
    "2026-12-27T03:30:19Z"
  ],
  "signals": [
    "2026-12-27T03:21:19Z",
    "2026-12-27T03:30:41Z"
  ],
  "creatives": [
    "2026-12-27T03:27:40Z",
    "2026-12-27T03:41:28Z"
  ],
  "execution": [
    "2026-12-27T03:27:36Z",
    "2026-12-27T03:42:52Z"
  ],
  "critics": [
    "2026-12-27T03:27:43Z",
    "2026-12-27T03:46:01Z"
  ]
}
NOTE="All eight teams contributed after staggered recovery. Included are 118 analytic or educational reviewers and one separate library accessibility reviewer each round. The work window covers distinct times and makes no claim of simultaneous activity."
if __name__=="__main__":
    reconcile(90,FILES,TIMES,"handoff-r90-91.json",NOTE)
