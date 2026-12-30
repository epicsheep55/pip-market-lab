from recover_receipts import reconcile
FILES={
  "signals": "r74-75.json",
  "edge": "r74-75.json",
  "research": "r74-75.json",
  "execution": "r74-75.json",
  "creatives": "r74-75.json",
  "engineering": "r74-75.json",
  "product": "r74-75.json",
  "critics": "r74-75.json"
}
TIMES={
  "signals": [
    "2026-12-27T02:10:46Z",
    "2026-12-27T02:14:11Z"
  ],
  "edge": [
    "2026-12-27T02:10:42Z",
    "2026-12-27T02:14:29Z"
  ],
  "research": [
    "2026-12-27T02:11:06Z",
    "2026-12-27T02:14:04Z"
  ],
  "execution": [
    "2026-12-27T02:10:37Z",
    "2026-12-27T02:15:01Z"
  ],
  "creatives": [
    "2026-12-27T02:10:51Z",
    "2026-12-27T02:16:31Z"
  ],
  "engineering": [
    "2026-12-27T02:11:01Z",
    "2026-12-27T02:16:39Z"
  ],
  "product": [
    "2026-12-27T02:11:12Z",
    "2026-12-27T02:16:59Z"
  ],
  "critics": [
    "2026-12-27T02:10:56Z",
    "2026-12-27T02:17:06Z"
  ]
}
NOTE="Original teams compared direct and wrapped-route explanations, accounting, timing, interpretation and verification on invented states. The first unavailable Depth pair bounds coverage. No subsequent normalized observation informs these examples."
if __name__=="__main__":
    reconcile(74,FILES,TIMES,"handoff-r74-75.json",NOTE)
