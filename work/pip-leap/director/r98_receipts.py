from recover_receipts import reconcile
FILES={
  "engineering": "r98-99.json",
  "execution": "r98-99.json",
  "creatives": "r98-99.json",
  "research": "r98-99.json",
  "critics": "r98-99.json",
  "edge": "r98-99.json",
  "signals": "r98-99.json",
  "product": "r98-99.json"
}
TIMES={
  "engineering": [
    "2026-12-27T04:17:39Z",
    "2026-12-27T04:21:27Z"
  ],
  "execution": [
    "2026-12-27T04:18:07Z",
    "2026-12-27T04:21:37Z"
  ],
  "creatives": [
    "2026-12-27T04:15:00Z",
    "2026-12-27T04:22:45Z"
  ],
  "research": [
    "2026-12-27T04:17:49Z",
    "2026-12-27T04:21:51Z"
  ],
  "critics": [
    "2026-12-27T04:18:15Z",
    "2026-12-27T04:22:05Z"
  ],
  "edge": [
    "2026-12-27T04:17:44Z",
    "2026-12-27T04:21:53Z"
  ],
  "signals": [
    "2026-12-27T04:18:11Z",
    "2026-12-27T04:24:22Z"
  ],
  "product": [
    "2026-12-27T04:17:17Z",
    "2026-12-27T04:24:29Z"
  ]
}
NOTE="All eight leads submitted named reviews of the released depth pair and account illustrations. One contributor reviewed separate generic library language. A second creative reviewer finished both stages and subsequently resumed for new work under the original identity. This is a cumulative record, not a simultaneous headcount."
if __name__=="__main__":
    reconcile(98,FILES,TIMES,"handoff-r98-99.json",NOTE)
