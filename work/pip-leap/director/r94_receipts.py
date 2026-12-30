from recover_receipts import reconcile
FILES={
  "engineering": "r94-95.json",
  "research": "r94-95.json",
  "execution": "r94-95.json",
  "critics": "r94-95.json",
  "signals": "r94-95.json",
  "creatives": "r94-95.json"
}
TIMES={
  "engineering": [
    "2026-12-27T03:39:29Z",
    "2026-12-27T04:04:10Z"
  ],
  "research": [
    "2026-12-27T03:39:12Z",
    "2026-12-27T04:04:38Z"
  ],
  "execution": [
    "2026-12-27T03:39:18Z",
    "2026-12-27T04:05:56Z"
  ],
  "critics": [
    "2026-12-27T03:40:14Z",
    "2026-12-27T04:06:06Z"
  ],
  "signals": [
    "2026-12-27T03:40:08Z",
    "2026-12-27T04:07:27Z"
  ],
  "creatives": [
    "2026-12-27T03:40:35Z",
    "2026-12-27T04:09:15Z"
  ]
}
NOTE="Six active teams. Product and Edge had completed their preceding stage and remained closed. The separate creative accessibility reviewer did not participate. All analytical evidence was limited to released records and synthetic cases."
if __name__=="__main__":
    reconcile(94,FILES,TIMES,"handoff-r94-95.json",NOTE)
