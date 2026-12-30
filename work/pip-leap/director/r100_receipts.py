from recover_receipts import reconcile
FILES={
  "critics": "r100-101.json",
  "engineering": "r100-101.json",
  "product": "r100-101.json",
  "creatives": "r100-101.json",
  "signals": "r100-101.json",
  "execution": "r100-101.json",
  "edge": "r100-101.json",
  "research": "r100-101.json"
}
TIMES={
  "critics": [
    "2026-12-27T04:21:30Z",
    "2026-12-27T04:35:00Z"
  ],
  "engineering": [
    "2026-12-27T04:21:05Z",
    "2026-12-27T04:53:22Z"
  ],
  "product": [
    "2026-12-27T04:21:40Z",
    "2026-12-27T04:53:56Z"
  ],
  "creatives": [
    "2026-12-27T04:20:53Z",
    "2026-12-27T04:54:38Z"
  ],
  "signals": [
    "2026-12-27T04:21:20Z",
    "2026-12-27T05:11:33Z"
  ],
  "execution": [
    "2026-12-27T04:20:59Z",
    "2026-12-27T05:12:12Z"
  ],
  "edge": [
    "2026-12-27T04:21:35Z",
    "2026-12-27T05:13:56Z"
  ],
  "research": [
    "2026-12-27T04:21:24Z",
    "2026-12-27T05:14:58Z"
  ]
}
NOTE="All eight teams returned work on thresholds for independently beating idle holdings, timing and denominators, or separate educational examples. The library accessibility assignment remains distinct from analytical results. Whole-unit examples do not imply execution."
if __name__=="__main__":
    reconcile(100,FILES,TIMES,"handoff-r100-101.json",NOTE)
