from recover_receipts import reconcile
FILES={
  "edge": "r86-87.json",
  "engineering": "r86-87.json",
  "execution": "r86-87.json",
  "research": "r86-87.json",
  "signals": "r86-87.json",
  "creatives": "r86-87.json",
  "critics": "r86-87.json"
}
TIMES={
  "edge": [
    "2026-12-27T02:59:39Z",
    "2026-12-27T03:10:21Z"
  ],
  "engineering": [
    "2026-12-27T03:00:21Z",
    "2026-12-27T03:24:24Z"
  ],
  "execution": [
    "2026-12-27T03:00:15Z",
    "2026-12-27T03:26:50Z"
  ],
  "research": [
    "2026-12-27T02:59:44Z",
    "2026-12-27T03:26:41Z"
  ],
  "signals": [
    "2026-12-27T02:59:03Z",
    "2026-12-27T03:30:41Z"
  ],
  "creatives": [
    "2026-12-27T03:00:26Z",
    "2026-12-27T03:38:56Z"
  ],
  "critics": [
    "2026-12-27T02:58:57Z",
    "2026-12-27T03:45:28Z"
  ]
}
NOTE="Seven teams contributed. Product has no preserved work in these rounds, and the separate creative reviewer was unavailable. The Creative receipt time is the director's verified file check."
if __name__=="__main__":
    reconcile(86,FILES,TIMES,"handoff-r86-87.json",NOTE)
