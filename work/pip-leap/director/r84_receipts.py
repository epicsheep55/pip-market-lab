from recover_receipts import reconcile
FILES={
  "edge": "r84-85.json",
  "engineering": "r84-85.json",
  "execution": "r84-85.json",
  "research": "r84-85.json",
  "signals": "r84-85.json",
  "critics": "r84-85.json",
  "creatives": "r84-85.json"
}
TIMES={
  "edge": [
    "2026-12-27T02:51:12Z",
    "2026-12-27T03:10:21Z"
  ],
  "engineering": [
    "2026-12-27T02:50:57Z",
    "2026-12-27T03:24:00Z"
  ],
  "execution": [
    "2026-12-27T02:50:34Z",
    "2026-12-27T03:26:14Z"
  ],
  "research": [
    "2026-12-27T02:51:43Z",
    "2026-12-27T03:26:11Z"
  ],
  "signals": [
    "2026-12-27T02:51:29Z",
    "2026-12-27T03:30:41Z"
  ],
  "critics": [
    "2026-12-27T02:50:40Z",
    "2026-12-27T03:32:44Z"
  ],
  "creatives": [
    "2026-12-27T02:52:10Z",
    "2026-12-27T03:31:45Z"
  ]
}
NOTE="Seven-team handoff. Product unavailable and one separate creative reviewer not part of this stream. Only direct named research contributions from retained rosters are counted."
if __name__=="__main__":
    reconcile(84,FILES,TIMES,"handoff-r84-85.json",NOTE)
