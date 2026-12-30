from recover_receipts import reconcile
FILES={
  "engineering": "r88-89.json",
  "execution": "r88-89.json",
  "research": "r88-89.json",
  "signals": "r88-89.json",
  "creatives": "r88-89.json",
  "critics": "r88-89.json"
}
TIMES={
  "engineering": [
    "2026-12-27T03:05:49Z",
    "2026-12-27T03:24:49Z"
  ],
  "execution": [
    "2026-12-27T03:05:41Z",
    "2026-12-27T03:27:27Z"
  ],
  "research": [
    "2026-12-27T03:09:09Z",
    "2026-12-27T03:27:11Z"
  ],
  "signals": [
    "2026-12-27T03:09:21Z",
    "2026-12-27T03:30:41Z"
  ],
  "creatives": [
    "2026-12-27T03:09:32Z",
    "2026-12-27T03:41:00Z"
  ],
  "critics": [
    "2026-12-27T03:09:27Z",
    "2026-12-27T03:45:43Z"
  ]
}
NOTE="Six teams contributed. Product was unavailable and Edge had closed its assignments before completing this project. One separate creative reviewer remained unavailable. Only returned named contributions are included."
if __name__=="__main__":
    reconcile(88,FILES,TIMES,"handoff-r88-89.json",NOTE)
