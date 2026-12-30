from recover_receipts import reconcile
FILES={
  "engineering": "r96-97.json",
  "research": "r96-97.json",
  "edge": "r96-97.json",
  "product": "r96-97.json",
  "critics": "r96-97.json",
  "signals": "r96-97.json",
  "execution": "r96-97.json",
  "creatives": "r96-97.json"
}
TIMES={
  "engineering": [
    "2026-12-27T04:00:43Z",
    "2026-12-27T04:04:36Z"
  ],
  "research": [
    "2026-12-27T04:01:27Z",
    "2026-12-27T04:05:06Z"
  ],
  "edge": [
    "2026-12-27T04:01:06Z",
    "2026-12-27T04:05:54Z"
  ],
  "product": [
    "2026-12-27T04:00:28Z",
    "2026-12-27T04:06:16Z"
  ],
  "critics": [
    "2026-12-27T04:01:21Z",
    "2026-12-27T04:07:18Z"
  ],
  "signals": [
    "2026-12-27T04:01:17Z",
    "2026-12-27T04:07:27Z"
  ],
  "execution": [
    "2026-12-27T04:00:39Z",
    "2026-12-27T04:07:19Z"
  ],
  "creatives": [
    "2026-12-27T04:01:33Z",
    "2026-12-27T04:10:43Z"
  ]
}
NOTE="All eight original teams returned staged R96 and R97 reviews. Six groups of five resumed on the released 3a evidence. The separate editorial reviewer was unassigned and remains an explicit gap. No 3b sale enters this handoff. Alternative amounts and closing marks in peer challenges are illustrative checks, outside the fixed-price study."
if __name__=="__main__":
    reconcile(96,FILES,TIMES,"handoff-r96-97.json",NOTE)
