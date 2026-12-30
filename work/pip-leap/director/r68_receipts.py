from recover_receipts import reconcile
FILES={
  "product": "r68-69.json",
  "research": "r68-69.json",
  "signals": "r68-69.json",
  "engineering": "r68-69.json",
  "critics": "r68-69.json",
  "edge": "r68-69.json",
  "creatives": "r68-69.partial.json",
  "execution": "r68-69.json"
}
TIMES={
  "product": [
    "2026-12-27T00:15:13Z",
    "2026-12-27T01:52:23Z"
  ],
  "research": [
    "2026-12-27T00:14:55Z",
    "2026-12-27T01:49:59Z"
  ],
  "signals": [
    "2026-12-27T00:15:08Z",
    "2026-12-27T01:58:52Z"
  ],
  "engineering": [
    "2026-12-27T00:14:59Z",
    "2026-12-27T02:01:58Z"
  ],
  "critics": [
    "2026-12-27T00:14:51Z",
    "2026-12-27T02:02:04Z"
  ],
  "edge": [
    "2026-12-27T00:14:40Z",
    "2026-12-27T02:04:30Z"
  ],
  "creatives": [
    "2026-12-27T00:15:04Z",
    "2026-12-27T02:04:37Z"
  ],
  "execution": [
    "2026-12-27T00:14:46Z",
    "2026-12-27T02:05:07Z"
  ]
}
NOTE="Partial peer review at the interruption. Preserved original results plus separately labeled recovery replies. No estimate replaces missing replies. Times identify director messages or first receipt verification. Counts are documented outcomes, not simultaneous activity."
if __name__=="__main__":
    reconcile(68,FILES,TIMES,"handoff-r68-69.json",NOTE)
