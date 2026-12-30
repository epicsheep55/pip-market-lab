from recover_receipts import reconcile
FILES={
  "product": "r66-67.json",
  "research": "r66-67-prefix-n9.json",
  "signals": "r66-67.json",
  "creatives": "r66-67.json",
  "critics": "r66-67.json",
  "edge": "r66-67.json",
  "engineering": "r66-67.json",
  "execution": "r66-67.json"
}
TIMES={
  "product": [
    "2026-12-27T00:00:51Z",
    "2026-12-27T00:07:37Z"
  ],
  "research": [
    "2026-12-27T00:00:40Z",
    "2026-12-27T02:01:21Z"
  ],
  "signals": [
    "2026-12-27T00:00:17Z",
    "2026-12-27T02:01:21Z"
  ],
  "creatives": [
    "2026-12-27T00:00:32Z",
    "2026-12-27T02:01:21Z"
  ],
  "critics": [
    "2026-12-27T00:00:37Z",
    "2026-12-27T02:01:21Z"
  ],
  "edge": [
    "2026-12-27T00:00:47Z",
    "2026-12-27T02:01:21Z"
  ],
  "engineering": [
    "2026-12-27T00:01:08Z",
    "2026-12-27T02:01:21Z"
  ],
  "execution": [
    "2026-12-27T00:00:22Z",
    "2026-12-27T02:05:07Z"
  ]
}
NOTE="Public-09 prefix and independent synthetic reviews only. Entries were recorded before the interruption or recovered from earlier individual replies. Later n10/n14 examinations are separate. Times identify director message or first file verification windows. Counts are documented outcomes, not simultaneous activity."
if __name__=="__main__":
    reconcile(66,FILES,TIMES,"handoff-r66-67.json",NOTE)
